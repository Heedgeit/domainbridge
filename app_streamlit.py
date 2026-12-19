"""DomainBridge web app: a thin Streamlit adapter over core/engine.py.
All decisions live in core/. Voice in uses Streamlit's microphone input + Groq Whisper; voice out uses edge-tts or the browser."""
import hashlib
import uuid
import streamlit as st
import streamlit.components.v1 as components

from build import build_engine
from core import config, diagnostics, voice
from core.llm_router import LLMRouter
from core.discovery import TRAITS, Discovery
from core.engine import Reply
from core.pathway import plain_text
from core.questions import rank_questions

st.set_page_config(page_title="DomainBridge", page_icon="🌉", layout="wide")

PERSONAS = {
    "Learner A: short bursts, tight reality": {
        "hours_per_week": 8, "timeframe_months": 6, "budget": "none", "internet": "unreliable", "device": "old_laptop",
        "electricity": "unstable", "session_length_pref": "short", "format_pref": "short_video", "completion_history": "drops_long",
        "learning_approach": "concept_first", "skill:spreadsheets_basic": 1, "skill:sql_basics": 0, "skill:python_basics": 0},
    "Learner B: long sessions, better setup": {
        "hours_per_week": 8, "timeframe_months": 6, "budget": "low", "internet": "reliable", "device": "good_laptop",
        "electricity": "stable", "session_length_pref": "long", "format_pref": "long_course", "completion_history": "finishes_long",
        "learning_approach": "practice_first", "skill:spreadsheets_basic": 1, "skill:sql_basics": 0, "skill:python_basics": 0},
}


def init():
    if "engine" in st.session_state:
        return
    engine = build_engine()
    sess = engine.open("web:" + uuid.uuid4().hex[:10], "web")
    st.session_state.update(engine=engine, sess=sess, history=[], choices=[], attachments=[], speak="", audio=None, last_audio="")
    push(engine.welcome(sess))


S = st.session_state


def html_widget(markup, height):
    (st.iframe if hasattr(st, "iframe") else components.html)(markup, height=height)


def push(reply: Reply):
    for m in reply.messages:
        if m:
            S.history.append(("assistant", m))
    S.choices, S.attachments = reply.choices, reply.attachments or S.get("attachments", [])
    S.audio = None
    if S.sess.voice_out and reply.speak:
        got = voice.synthesize(reply.speak)
        S.audio = got[0] if got else None
        S.speak = reply.speak


LABELS = {"sched:start": "Add to my calendar", "community:buddy": "Find a study buddy", "community:link": "Get Telegram notifications", "menu": "Back to menu", "checkin": "Weekly check-in", "progress:log:15": "Log 15 min", "progress:log:30": "Log 30 min", "progress:log:60": "Log 1 hour", "progress:step": "I finished this step", "progress": "My progress", "community": "Community"}


def choose(cid):
    label = next((c.label for c in S.choices if c.id == cid), LABELS.get(cid, cid))
    S.history.append(("user", label))
    S.attachments = []
    push(S.engine.on_choice(S.sess, cid))


def say_text(text):
    S.history.append(("user", "••••••" if S.engine.secret_prompt(S.sess) else text))
    S.attachments = []
    push(S.engine.command(S.sess, *text[1:].partition(" ")[::2]) if text.startswith("/") else S.engine.on_text(S.sess, text))


def correct(dim, key):
    lib = S.sess.lib or S.engine.base_lib
    label = S[key]
    value = next((v for v, lab in lib.get(dim).options if lab == label), None)
    if value is None or value == S.sess.store.items[dim].value:
        return
    S.sess.store.answer(dim, value, source="correction")
    if S.sess.pathway is not None or S.sess.mode == "planned":
        push(S.engine.rebuild(S.sess, f"learner correction: {dim}"))


def change_goal():
    name = S["goal_select"]
    role = next(r for r in S.engine.registry.all_roles() if r.name == name)
    if role.role_id != S.sess.store.goal_role:
        push(S.engine.change_goal(S.sess, role.role_id))


def load_persona(name):
    S.history, S.attachments = [], []
    push(S.engine.load_demo(S.sess, "junior_data_analyst", PERSONAS[name], name))


def toggle_voice():
    S.sess.voice_out = S["voice_toggle"]


def reset():
    for k in list(S.keys()):
        del S[k]


init()
E, SESS = S.engine, S.sess
lib = SESS.lib or E.base_lib

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("Your goal")
    names = [r.name for r in E.registry.all_roles()]
    if SESS.store.goal_role:
        cur = E.registry.role(SESS.store.goal_role).name
        st.selectbox("Goal", names, index=names.index(cur), key="goal_select", on_change=change_goal, label_visibility="collapsed")
    else:
        st.caption("Not chosen yet. Tell me, or let's explore together.")
    prof = SESS.disc_state.get("profile", {})
    if any(v > 0 for v in prof.values()):
        st.caption("What I'm noticing about your interests")
        st.bar_chart({t: max(v, 0) for t, v in prof.items()}, height=140)
    st.checkbox("Voice replies", value=SESS.voice_out, key="voice_toggle", on_change=toggle_voice)
    st.header("What I know about you")
    if not SESS.store.items:
        st.caption("Nothing yet.")
    for dim, item in list(SESS.store.items.items()):
        d = lib.get(dim)
        if d is None:
            continue
        labels = [lab for _, lab in d.options]
        cur = lib.label_for(dim, item.value)
        if cur not in labels:
            labels = [cur] + labels
        key = f"fix_{dim}"
        st.selectbox(d.label, labels, index=labels.index(cur), key=key, on_change=correct, args=(dim, key),
                     help=f"{item.evidence_type.replace('_', ' ')}, confidence {item.confidence:.0%}")
    with st.expander("🔧 Setup check"):
        st.caption("Tests each key and service and shows the real error if one fails.")
        if st.button("Run setup check", key="run_checks"):
            with st.spinner("Checking..."):
                S.checks = diagnostics.run_checks(router=getattr(E.provider, "router", None) or LLMRouter())
        for c in S.get("checks", []):
            st.markdown(f"{diagnostics.ICON[c.status]} **{c.name}**: {c.detail}")
            if c.fix and c.status != diagnostics.PASS:
                st.caption("Fix: " + c.fix)
    st.divider()
    st.subheader("Demo learners")
    for name in PERSONAS:
        st.button(name, key=f"p_{name}", on_click=load_persona, args=(name,), width="stretch")
    st.button("Start over", on_click=reset, width="stretch")
    llm = E.provider.name + (f" ({E.provider.router.used_today()}/{E.provider.router.budget} calls today)" if hasattr(E.provider, "router") else " (no model calls)")
    st.caption(f"Language model: **{llm}**. YouTube discovery: **{'on' if E.yt else 'off (search links only)'}**. "
               f"Agents: **{'LangGraph' if E.agents.graph else 'built-in graph runner'}**. Domains: {len(E.registry.packs)}.")

# ------------------------------------------------------------------ main
st.title("🌉 DomainBridge")
st.caption("Find your path into tech and get a plan that fits your real life.")
left, right = st.columns([1, 1.25], gap="large")

with left:
    st.subheader("Conversation")
    for role_, text in S.history:
        with st.chat_message(role_):
            st.write(text)
    if S.audio:
        st.audio(S.audio, format="audio/mpeg", autoplay=False)
    for i, c in enumerate(S.choices):
        st.button(c.label, key=f"c_{len(S.history)}_{i}", on_click=choose, args=(c.id,), width="stretch")
    for att in S.attachments:
        st.download_button(f"Download {att.filename}", att.data, att.filename, att.mime, key=f"dl_{len(S.history)}")
    mic, spk, note = st.columns([1.2, 1, 6])
    with mic.popover("🎤", help="Speak your answer"):
        clip = st.audio_input("Speak, then wait for the text", label_visibility="collapsed")
    with spk:
        last = next((t for r, t in reversed(S.history) if r == "assistant"), "")
        html_widget(voice.speak_button_html(last), 40)
    note.caption("🎤 speak your answer · 🔊 hear the last question or answer")
    if clip is not None:
        h = hashlib.sha1(clip.getvalue()).hexdigest()
        if h != S.last_audio:
            S.last_audio = h
            heard, err = voice.transcribe_ex(clip.getvalue(), "voice.wav", router=getattr(E.provider, "router", None) or LLMRouter())
            if heard:
                SESS.voice_out = True
                say_text(heard)
                st.rerun()
            else:
                st.warning(err)

with right:
    pw = E.ensure_pathway(SESS) if SESS.store.goal_role and (SESS.pathway is not None or SESS.mode == "planned") else None
    if pw is None:
        st.info("Your pathway will appear here once I know enough.")
    else:
        st.caption("Next steps, available any time")
        for col, (lab, cid) in zip(st.columns(6), [("📅 Calendar", "sched:start"), ("👥 Community", "community"), ("🤝 Study buddy", "community:buddy"),
                                                   ("📈 Progress", "progress"), ("✅ Check-in", "checkin"), ("🔔 Telegram", "community:link")]):
            col.button(lab, key=f"qa_{cid}", on_click=choose, args=(cid,), width="stretch")
        tabs = st.tabs(["Pathway", "Progress", "Why this plan", "Community", "Agents", "Questions", "Audit"])
        with tabs[0]:
            if SESS.changes:
                st.success("Plan updated:\n\n" + "\n".join(f"- {c}" for c in SESS.changes))
            if pw.advisory:
                st.warning(pw.advisory)
            (st.success if pw.feasible else st.warning)(
                f"{'Fits' if pw.feasible else 'Does not fit'} your timeframe: about {pw.weeks_needed} weeks needed, {pw.weeks_available} available, at {pw.pace_hours_per_week:.1f} h/week.")
            m1, m2, m3 = st.columns(3)
            m1.metric("Core hours", f"{pw.core_hours:.0f}")
            m2.metric("Confidence", f"{pw.confidence:.0%}")
            m3.metric("Risk level", f"{pw.risk_level}/3")
            sp = pw.session_plan
            st.markdown(f"**Your rhythm:** about {sp['minutes_per_day']} minutes a day, {sp['days_per_week']} days a week, in short lessons." if sp["style"] == "daily micro-sessions"
                        else f"**Your rhythm:** {sp['sessions_per_week']} sessions a week of about {sp['session_minutes']} minutes.")
            for n in sp["notes"] + SESS.live_notes:
                st.caption("• " + n)
            for step in pw.steps:
                tag = " (beyond your timeframe)" if step.beyond_timeframe else ""
                with st.expander(f"Weeks {step.start_week}-{step.end_week}: {step.skill_name}{tag}", expanded=step.step_id == "s1"):
                    if step.resource:
                        r = step.resource
                        title = f"[{r['title']}]({r['url']})" if r["url"] else r["title"]
                        badge = " :orange-badge[found live, not reviewed]" if r.get("origin") == "live" else ""
                        st.markdown(f"**Resource:** {title} ({r['provider']}, {r['format'].replace('_', ' ')}, {'free' if r['cost_usd'] == 0 else '$' + format(r['cost_usd'], 'g')}){badge}")
                        st.markdown(f"**How to study:** {step.study_note}")
                    else:
                        st.error("No eligible resource fits your constraints yet.")
                    st.markdown(f"**Done when:** {step.completion_criteria}")
                    st.caption(f"{step.hours:.0f} hours, {step.importance}")
                    more = [a for a in step.alternatives if a.get("url")]
                    if more:
                        st.markdown("**More options:** " + " · ".join(f"[{a['title']}]({a['url']})" + (" (live)" if a["origin"] == "live" else "") for a in more))
                    st.markdown("**Find videos:** " + " · ".join(f"[{lk['label']}]({lk['url']})" for lk in step.search_links))
                    st.markdown("**Quick explainers** (short and unvetted, use them to get the idea, then practise): " + " · ".join(f"[{e['label']}]({e['url']})" for e in step.explainers))
                    if step.creators:
                        st.markdown("**People worth following:** " + " · ".join(f"[{c['name']} ({c['platform']})]({c.get('url') or '#'})" for c in step.creators))
            for a in pw.alternatives:
                st.info(a)
            if getattr(E.provider, "router", None):
                if st.button("Explain in plain language"):
                    st.write(E.provider.simplify(plain_text(pw)) or "The model is unavailable right now (daily free quota).")
        with tabs[1]:
            data = E.progress_data(SESS)
            if data is None:
                st.info("Create a nickname and PIN (your profile can stay private) to save your plan and track your progress. You can then come back from any device.")
                st.button("Create a nickname and PIN, or sign in", on_click=choose, args=("progress",))
            else:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Plan complete", f"{data['percent']:.0%}")
                m2.metric("This week", f"{data['week_minutes']} min", help=f"Target about {data['week_target']} minutes")
                m3.metric("Study streak", f"{data['streak']} day(s)")
                m4.metric("Status", data["status"].capitalize())
                st.progress(min(1.0, data["percent"]))
                b1, b2, b3, b4 = st.columns(4)
                b1.button("Log 15 min", on_click=choose, args=("progress:log:15",), key="pl15")
                b2.button("Log 30 min", on_click=choose, args=("progress:log:30",), key="pl30")
                b3.button("Log 1 hour", on_click=choose, args=("progress:log:60",), key="pl60")
                b4.button("I finished this step", on_click=choose, args=("progress:step",), key="plstep")
                for x in data["steps"]:
                    st.progress(min(1.0, x["pct"]), text=f"{x['step'].skill_name}: {x['status']} ({x['logged']:.1f} of {x['step'].hours:.0f} h)")
                st.caption("Time you log here, and sessions you mark Done in Telegram, are credited to your steps in order.")
        with tabs[2]:
            from core.pathway import explain_markdown
            st.markdown(explain_markdown(pw))
            st.markdown("**Domain facts behind this plan**")
            for f in pw.facts_used:
                st.markdown(f"- {f['statement']} *({f['independent_sources']} independent source group(s)" + (f"; not counted yet: {', '.join(f['pending'])}" if f["pending"] else "") + (")*" if f["reviewed"] else "; unreviewed)*"))
            st.markdown("**Risk flags**")
            for fl in pw.risk_flags or [{"level": 0, "kind": "none", "text": "No flags."}]:
                st.markdown(f"- Level {fl['level']}: **{fl['kind']}**. {fl['text']}")
        with tabs[3]:
            st.markdown("**Communities worth joining (free)**")
            for c in E.community.recommend(SESS.pack.domain_id, SESS.prefs.get("country"), limit=5):
                st.markdown(f"- [{c['name']}]({c['url']}) ({c['platform']}): {c['description']}")
            home = E.community.home_for(SESS.pack.domain_id)
            st.markdown("**The DomainBridge community**")
            st.write(f"{home['members']} member(s) so far.")
            if home["link"]:
                st.link_button("Open the community group", home["link"])
            else:
                st.caption("The home group isn't set up yet. See docs/TELEGRAM_COMMUNITY_SETUP.md.")
            st.button("Join, sign in, find a study buddy", on_click=choose, args=("community",))
            st.caption("Membership is opt-in with a nickname and PIN. Only your nickname, goal, weekly hours and study time are visible to others; no email or phone number is collected.")
        with tabs[4]:
            st.caption("Agents that built and checked this plan. Planning, scoring and verification use no model calls.")
            for t in SESS.trace:
                st.markdown(f"- **{t['agent']}**: {t['did']}")
        with tabs[5]:
            rows = [{"Dimension": c.dim, "Relevance": round(c.relevance, 2), "Class": c.classification, "Plan impact": f"{c.impact:.0%}", "Priority": round(c.priority, 3)}
                    for c in rank_questions(SESS.pack, SESS.lib, SESS.store)]
            st.dataframe(rows, hide_index=True, width="stretch") if rows else st.write("Nothing left worth asking.")
            if SESS.disc_state.get("asked"):
                d = Discovery(E.registry).load(SESS.disc_state)
                st.markdown("**How the goal was chosen (interest fit)**")
                st.dataframe([{"Role family": fam, "Fit": round(fit, 2)} for fam, _, fit in d.families()], hide_index=True, width="stretch")
            st.markdown("**Context interactions** I(A,B) = U(A,B) − U(A) − U(B) + U(∅)")
            st.dataframe(SESS.interactions, hide_index=True, width="stretch")
        with tabs[6]:
            for rec in reversed(E.audit.records):
                with st.expander(f"{rec['timestamp']}: {rec['trigger']}"):
                    st.json(rec)

prompt = st.chat_input("Tell me about your goal, your situation, or what you enjoy")
if prompt:
    say_text(prompt)
    st.rerun()
