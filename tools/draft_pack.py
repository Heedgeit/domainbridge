"""Pack-builder agent: asks the free-tier model to DRAFT a new domain pack, validates it, and saves it for human review.
    python tools/draft_pack.py "Mobile app development (Flutter)" mobile_flutter
Costs 1-2 model calls. The draft is written to data/packs_drafts/ and is NEVER loaded by the app until you review it,
fix the facts and links, and move it into data/packs/. Model-drafted facts and links can be wrong, so every draft is marked unreviewed."""
import json
import sys
from pathlib import Path
sys.path.insert(0, ".")
from core.llm_router import LLMRouter
from core.packcheck import validate_pack

PROMPT = """Draft a beginner learning-pathway pack for the domain below as ONE JSON object with keys:
domain_id, name, label, review_status, sources, facts, skills, roles, resources.
Rules: 6-10 skills; each skill has skill_id, name, hours_by_level (4 increasing numbers starting 0), prerequisites [{skill,min_level}], completion_criteria,
order, askable, question_label, search_query, concept (true if theory-only). Roles have role_id, name, aliases, summary, traits (keys only from:
visual, logic, security, data, empathy, interactive; values 0-1), advisory, family, family_label, requirements [{skill_id,target_level,importance (core|recommended),fact_ids}].
Include a source with source_id src_youtube_live (reliability 0.55, status valid), src_expert and src_jobs_sample (status pending). Every skill needs at least two resources
with fields resource_id, skill_id, title, provider, format (short_video|long_video_course|interactive|reading|project|live_workshop), unit_minutes, total_minutes, chunkable,
cost_usd, connectivity (offline_ok|download_ok|light|streaming), device_needs (phone_ok|low_laptop|standard_laptop), source_id, quality, confidence, verified false, url, note.
Only use URLs you are certain exist (official sites); otherwise set url to null. Mark every fact reviewed false. Return JSON only. Domain: """


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    topic, domain_id = sys.argv[1], sys.argv[2]
    router = LLMRouter()
    if not router.available():
        raise SystemExit("No model key found. Set GROQ_API_KEY (or another provider key) in .env.")
    raw = router.chat("You are a careful curriculum designer. Reply with JSON only.", PROMPT + topic, json_mode=True, temperature=0.2, max_tokens=6000, use_cache=False)
    try:
        pack = json.loads(raw)
    except (TypeError, ValueError):
        raise SystemExit("The model did not return valid JSON. Try again or use a larger model (set GROQ_MODELS).")
    pack["domain_id"] = domain_id
    pack["review_status"] = "UNREVIEWED DRAFT written by a model: verify every fact, link and number before use."
    for f in pack.get("facts", []):
        f["reviewed"] = False
    problems = validate_pack(pack)
    out = Path("data/packs_drafts")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{domain_id}.json").write_text(json.dumps(pack, indent=2, ensure_ascii=False))
    print(f"Saved data/packs_drafts/{domain_id}.json")
    print("Validation problems to fix before use:" if problems else "Validation passed. Now review every fact and link by hand.")
    for p in problems:
        print(" -", p)


if __name__ == "__main__":
    main()
