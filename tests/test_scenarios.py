import json
import pytest
from core import config
from core.audit import AuditLog
from core.context import ContextStore
from core.context_library import Library
from core.decision import adaptive_alphas, weighted_geometric
from core.domain import DomainRegistry
from core.llm import extract_rules, validate_updates
from core.pathway import build_pathway, diff_pathways, interaction_effects, plan_utility
from core.questions import next_question
from core.schemas import ContextUpdate

ROLE = "junior_data_analyst"
A = {"hours_per_week": 8, "timeframe_months": 6, "budget": "none", "internet": "unreliable", "device": "old_laptop",
     "electricity": "unstable", "session_length_pref": "short", "format_pref": "short_video", "completion_history": "drops_long",
     "skill:spreadsheets_basic": 1, "skill:sql_basics": 0}
B = {**A, "budget": "low", "internet": "reliable", "device": "good_laptop", "electricity": "stable",
     "session_length_pref": "long", "format_pref": "long_course", "completion_history": "finishes_long"}


@pytest.fixture(scope="module")
def pack():
    return DomainRegistry().packs["data_ai_skills"]


def formats(pw):
    return {s.skill_id: s.resource["format"] for s in pw.steps if s.resource}


def test_extraction_of_a_realistic_message():
    msg = ("I want to become a data analyst in 6 months. I have about 8 hours a week, no budget, a mid-range phone and an older laptop. "
           "My internet is unreliable. I know a little Excel but no SQL. I like short videos and I fall asleep in long courses.")
    got = {u.dimension: u.value for u in extract_rules(msg)}
    assert got["hours_per_week"] == 8 and got["timeframe_months"] == 6 and got["budget"] == "none"
    assert got["device"] == "old_laptop" and got["internet"] == "unreliable"
    assert got["skill:spreadsheets_basic"] == 1 and got["skill:sql_basics"] == 0
    assert got["session_length_pref"] == "short" and got["completion_history"] == "drops_long"


def test_llm_proposals_must_quote_the_learner(pack):
    lib = Library(pack)
    raw = [{"dimension": "budget", "value": "none", "quote": "no budget"},
           {"dimension": "budget", "value": "medium", "quote": "i am rich"},          # invented quote
           {"dimension": "device", "value": "spaceship", "quote": "no budget"}]       # invalid value
    out = validate_updates(raw, "I have no budget", lib)
    assert [(u.dimension, u.value) for u in out] == [("budget", "none")]


def test_learner_shape_changes_the_pathway(pack):
    a, b = build_pathway(pack, ROLE, A), build_pathway(pack, ROLE, B)
    assert a.session_plan["style"] == "daily micro-sessions" and b.session_plan["style"] == "focused sessions"
    assert formats(a)["spreadsheets_basic"] == "short_video"
    assert formats(b)["spreadsheets_basic"] == "long_video_course"
    assert any(s.study_note.startswith("About") and "short lesson" in s.study_note for s in a.steps)


def test_budget_none_excludes_paid_resources(pack):
    pw = build_pathway(pack, ROLE, A)
    assert all(s.resource["cost_usd"] == 0 for s in pw.steps if s.resource)
    assert any("above your budget" in e["reason"] for s in pw.steps for e in s.excluded)


def test_budget_low_can_select_a_paid_option(pack):
    pw = build_pathway(pack, ROLE, B)
    paid = [s for s in pw.steps if s.resource and s.resource["cost_usd"] > 0]
    assert paid and any(f["kind"] == "financial" for f in pw.risk_flags)


def test_phone_only_leaves_a_visible_gap_not_a_silent_one(pack):
    pw = build_pathway(pack, ROLE, {**A, "device": "phone_only"})
    viz = next(s for s in pw.steps if s.skill_id == "data_viz_bi")
    assert viz.resource is None and pw.risk_level == 3
    assert any("No eligible resource" in a for a in pw.alternatives)


def test_prerequisites_are_ordered_and_pulled_in(pack):
    pw = build_pathway(pack, ROLE, {**A, "skill:spreadsheets_basic": 0})
    order = [s.skill_id for s in pw.steps]
    assert order.index("sql_basics") < order.index("sql_joins_agg")
    assert order.index("data_viz_bi") < order.index("data_storytelling") < order.index("portfolio_project")
    # a beginner who claims pandas-level progress but has no python still gets the prerequisite
    pw2 = build_pathway(pack, ROLE, {**B, "hours_per_week": 20})
    o2 = [s.skill_id for s in pw2.steps]
    assert "pandas_analysis" in o2 and o2.index("python_basics") < o2.index("pandas_analysis")


def test_infeasible_plan_gets_alternatives(pack):
    pw = build_pathway(pack, ROLE, {**A, "hours_per_week": 5})
    assert not pw.feasible and pw.risk_level >= 2
    text = " ".join(pw.alternatives)
    assert "Extend the timeframe" in text and "hours a week" in text
    assert any(s.beyond_timeframe for s in pw.steps)


def test_extra_time_adds_recommended_skills(pack):
    tight, roomy = build_pathway(pack, ROLE, A), build_pathway(pack, ROLE, {**A, "hours_per_week": 14})
    assert "Data analysis with pandas" in tight.deferred_recommended
    assert {"python_basics", "pandas_analysis"} <= {s.skill_id for s in roomy.steps}


def test_missing_dimensions_are_not_zero():
    x = {"R": 0.8, "Q": 0.8, "A": 0.8, "T": None, "C": 0.8}
    s, cov, obs = weighted_geometric(x, config.BASE_ALPHA)
    assert s == pytest.approx(0.8) and cov == pytest.approx(0.8)         # renormalised, not dragged to zero
    s2, _, _ = weighted_geometric({"R": 0.8, "Q": None, "A": None, "T": None, "C": 0.8}, config.BASE_ALPHA)
    assert s2 is None                                                    # below minimum evidence coverage


def test_adaptive_weights_are_bounded_and_normalised():
    a = adaptive_alphas({"budget": "none", "internet": "offline_mostly", "device": "phone_only"})
    assert sum(a.values()) == pytest.approx(1.0)
    assert a["A"] > a["R"] and a["A"] / a["R"] <= config.M_MAX / config.M_MIN + 1e-9


def test_pending_sources_are_not_counted_as_corroboration(pack):
    pw = build_pathway(pack, ROLE, A)
    sql = next(s for s in pw.steps if s.skill_id == "sql_basics")
    assert sql.independent_sources == 2            # expert + sqlbolt; the pending job sample is excluded
    assert any("pending" in p for p in sql.pending_sources)


def test_conflicts_are_never_silently_overwritten(pack):
    st = ContextStore()
    st.propose([ContextUpdate("budget", "none")])
    applied, conflicts = st.propose([ContextUpdate("budget", "medium")])
    assert st.items["budget"].value == "none" and len(conflicts) == 1
    st.resolve_conflict(0, accept_new=True)
    assert st.items["budget"].value == "medium" and st.items["budget"].history


def test_question_selector_asks_critical_first_then_stops(pack):
    lib, st = Library(pack), ContextStore()
    st.set_goal(ROLE, "x")
    asked = []
    while True:
        q = next_question(pack, lib, st)
        if q is None:
            break
        asked.append(q)
        st.asked.append(q.dim)
        st.answer(q.dim, q.options[0][0])
    assert {c.dim for c in asked[:3]} == {"hours_per_week", "timeframe_months", "budget"}
    assert len(asked) <= config.MAX_QUESTIONS
    assert "motivation_style" not in {c.dim for c in asked}              # screened out as low relevance


def test_known_context_is_not_asked_again(pack):
    lib, st = Library(pack), ContextStore()
    st.set_goal(ROLE, "x")
    st.propose(extract_rules("I have 8 hours a week for 6 months and no budget"))
    q = next_question(pack, lib, st)
    assert q.dim not in {"hours_per_week", "timeframe_months", "budget"}


def test_correction_updates_the_pathway_and_reports_the_diff(pack):
    before, after = build_pathway(pack, ROLE, A), build_pathway(pack, ROLE, {**A, "device": "phone_only"})
    changes = diff_pathways(before, after)
    assert any("Dashboards" in c for c in changes)


def test_interaction_effects_are_computed(pack):
    out = interaction_effects(pack, ROLE, A)
    assert len(out) == 5 and all(i["outcome"] in {"accept", "defer", "reject"} for i in out)


def test_plan_utility_is_a_bounded_score(pack):
    assert 0 < plan_utility(build_pathway(pack, ROLE, A)) <= 1


def test_audit_records_inputs_evidence_and_alternatives(pack, tmp_path):
    log = AuditLog(path=tmp_path / "audit.jsonl")
    rec = log.record("test", build_pathway(pack, ROLE, A), 1)
    line = json.loads((tmp_path / "audit.jsonl").read_text().splitlines()[0])
    assert line["decision_id"] == rec["decision_id"] and line["evidence_used"] and line["alternatives"]
