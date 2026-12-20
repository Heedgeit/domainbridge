import json
from core.engine import Engine, Session
from core.llm import ChatProvider, RulesProvider
from core.llm_router import LLMRouter


SOURCE = {
    "id": 4, "url": "https://example.org/data-guide", "title": "Data guide",
    "publisher": "Example Institute", "source_type": "research", "published_at": "2026-08-01",
    "fetched_at": "2026-12-19T00:00:00Z",
    "excerpt": "Data analysis involves examining information to find patterns and communicate findings.",
}


class StubKnowledge:
    def __init__(self, hits):
        self.hits = hits
        self.queries = []

    def retrieve(self, query, limit=3):
        self.queries.append((query, limit))
        return self.hits


class GroundedProvider(RulesProvider):
    def __init__(self):
        self.seen = None

    def answer_from_sources(self, question, sources):
        self.seen = (question, sources)
        return "Data analysis finds patterns in information. [1]"


def test_engine_answers_with_retrieved_citations_and_source_metadata():
    provider = GroundedProvider()
    engine = Engine(provider=provider)
    engine.knowledge = StubKnowledge([SOURCE])
    reply = engine.on_text(Session(), "What is data analysis?")
    assert "finds patterns" in reply.messages[0]
    assert "[1] Data guide" in reply.messages[0]
    assert SOURCE["url"] in reply.messages[0]
    assert provider.seen[0] == "What is data analysis?"
    assert provider.seen[1] == [SOURCE]


def test_no_match_is_a_clear_no_guess_fallback():
    engine = Engine(provider=RulesProvider())
    engine.knowledge = StubKnowledge([])
    reply = engine.on_text(Session(), "What is quantum computing?")
    assert "couldn't find an approved, reviewed source" in reply.messages[0]
    assert "won't guess" in reply.messages[0]


def test_active_discovery_question_is_not_intercepted_as_rag():
    engine = Engine(provider=RulesProvider())
    engine.knowledge = StubKnowledge([SOURCE])
    session = Session()
    session.pending = {"kind": "plan", "dim": "hours_per_week", "text": "How many hours can you study?"}
    reply = engine.on_text(session, "How many hours can I study?")
    assert engine.knowledge.queries == []
    assert reply.messages


def test_chat_provider_prompt_marks_source_text_untrusted_and_cites_ids(tmp_path):
    captured = {}

    def transport(url, headers, payload, timeout):
        captured.update(payload)
        return {"choices": [{"message": {"content": "It finds patterns. [1]"}}]}

    router = LLMRouter(keys={"groq": "test"}, models={"groq": "test-model"}, transport=transport,
                       usage_path=tmp_path / "usage.json", cache_path=tmp_path / "cache.json")
    provider = ChatProvider(router)
    answer = provider.answer_from_sources("What is data analysis?", [SOURCE])
    assert answer.endswith("[1]")
    prompt = captured["messages"][0]["content"]
    user_payload = json.loads(captured["messages"][1]["content"])
    assert "untrusted quoted data" in prompt
    assert user_payload["sources"][0]["citation"] == "[1]"
    assert user_payload["sources"][0]["url"] == SOURCE["url"]


def test_chat_provider_rejects_uncited_or_unknown_citations(tmp_path):
    outputs = iter(("Unsupported answer without citations.", "Claim with invented source [7]."))

    def transport(url, headers, payload, timeout):
        return {"choices": [{"message": {"content": next(outputs)}}]}

    router = LLMRouter(keys={"groq": "test"}, models={"groq": "test-model"}, transport=transport,
                       usage_path=tmp_path / "usage.json", cache_path=tmp_path / "cache.json")
    provider = ChatProvider(router)
    assert provider.answer_from_sources("Question?", [SOURCE]) is None
    assert provider.answer_from_sources("Another question?", [SOURCE]) is None
