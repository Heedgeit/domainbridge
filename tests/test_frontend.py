from fastapi.testclient import TestClient

from frontend.server import app


def test_standard_frontend_serves_and_runs_a_conversation():
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200 and "Your learning path" in page.text
    assert client.get("/static/styles.css").status_code == 200

    opened = client.get("/api/session").json()
    assert opened["session_id"] and opened["messages"] and opened["choices"]
    response = client.post("/api/message", json={
        "session_id": opened["session_id"],
        "text": "I want to become a frontend developer, with 8 hours a week, free resources, and an old laptop.",
    })
    assert response.status_code == 200
    state = response.json()
    assert state["goal"] and state["goal"]["id"] == "frontend_developer"
    assert state["known"] and state["choices"]
    assert "GROQ_API_KEY" not in response.text


def test_community_choice_returns_visible_next_step_prompts():
    client = TestClient(app)
    state = client.get("/api/session").json()
    sid = state["session_id"]
    state = client.post("/api/message", json={
        "session_id": sid,
        "text": "I want to become a frontend developer, 8 hours a week, in 6 months, no budget.",
    }).json()
    # Answer the planning questions until the pathway exists.
    for _ in range(20):
        if state.get("pathway"):
            break
        answer = next((c for c in state["choices"] if c["id"].startswith("ans:")), None)
        assert answer, state["messages"]
        state = client.post("/api/choice", json={"session_id": sid, "choice_id": answer["id"]}).json()

    state = client.post("/api/choice", json={"session_id": sid, "choice_id": "community"}).json()
    assert state["messages"] and any(c["id"] == "community:join" for c in state["choices"])
    state = client.post("/api/choice", json={"session_id": sid, "choice_id": "community:join"}).json()
    assert "What nickname would you like?" in state["messages"][0]
    state = client.post("/api/message", json={"session_id": sid, "text": "Learner01"}).json()
    assert "Choose a PIN" in state["messages"][0]


def test_personal_story_gets_an_open_followup_before_any_discovery_cards():
    from core.engine import Engine
    from core.llm import RulesProvider
    from core.storage import Storage

    engine = Engine(provider=RulesProvider(), storage=Storage(":memory:"))
    session = engine.open("story:test", "web")
    reply = engine.on_text(session, "When I was growing up, we used to sell second-hand things.")
    assert session.pending["kind"] == "story"
    assert "Which part did you enjoy" in reply.messages[0]
    assert not any(choice.id.startswith("disc:") for choice in reply.choices)

    reply = engine.on_text(session, "I liked tracking sales and comparing which things sold quickly.")
    assert session.pending["kind"] == "story"
    assert not any(choice.id.startswith("disc:") for choice in reply.choices)
    assert "Which part" in reply.messages[0]

    reply = engine.on_text(session, "I also enjoyed talking with customers and arranging the items.")
    assert session.recs and session.pending is None
    assert any(choice.id.startswith("rec:") for choice in reply.choices)
    assert any("clues" in message for message in reply.messages)


def test_unsure_learner_gets_reassurance_then_open_conversation_before_cards():
    from core.engine import Engine
    from core.llm import RulesProvider
    from core.storage import Storage

    engine = Engine(provider=RulesProvider(), storage=Storage(":memory:"))
    session = engine.open("unsure:test", "web")
    reply = engine.on_text(session, "My uncle wants me to learn a tech skill, but I don't know what to do. I don't think tech is for me.")
    assert session.pending == {"kind": "discover_chat", "stage": "permission"}
    assert "many different kinds" in reply.messages[0]
    assert {c.id for c in reply.choices} == {"discover:continue", "discover:cards"}

    reply = engine.on_text(session, "continue")
    assert session.pending == {"kind": "discover_chat", "stage": "interest"}
    assert "What are some things you enjoy doing" in reply.messages[0]
    assert not any(c.id.startswith("disc:") for c in reply.choices)

    reply = engine.on_text(session, "I like planning parties and arranging the decorations.")
    assert session.pending["kind"] == "discover_chat"
    assert not any(c.id.startswith("disc:") for c in reply.choices)
    reply = engine.on_text(session, "I also like choosing colours and making the place look good.")
    assert session.recs and any(c.id.startswith("rec:") for c in reply.choices)
    assert not any(c.id.startswith("disc:") for c in reply.choices)


def test_guided_discovery_cards_are_opt_in():
    from core.engine import Engine
    from core.llm import RulesProvider
    from core.storage import Storage

    engine = Engine(provider=RulesProvider(), storage=Storage(":memory:"))
    session = engine.open("guided:test", "web")
    reply = engine.on_choice(session, "explore")
    assert session.pending["kind"] == "discover_chat"
    reply = engine.on_choice(session, "discover:cards")
    assert session.pending["kind"] == "disc"
    assert any(c.id.startswith("disc:") for c in reply.choices)


def test_frontend_calendar_action_returns_a_downloadable_ics():
    import base64

    client = TestClient(app)
    state = client.get("/api/session").json()
    sid = state["session_id"]
    state = client.post("/api/message", json={
        "session_id": sid,
        "text": "I want to become a frontend developer, 8 hours a week, in 6 months, no budget.",
    }).json()
    for _ in range(20):
        if state.get("pathway"):
            break
        answer = next((c for c in state["choices"] if c["id"].startswith("ans:")), None)
        assert answer
        state = client.post("/api/choice", json={"session_id": sid, "choice_id": answer["id"]}).json()
    state = client.post("/api/choice", json={"session_id": sid, "choice_id": "sched:start"}).json()
    assert any(c["id"] == "sched:tod:evening" for c in state["choices"])
    state = client.post("/api/choice", json={"session_id": sid, "choice_id": "sched:tod:evening"}).json()
    assert state["attachments"] and state["attachments"][0]["filename"].endswith(".ics")
    calendar = base64.b64decode(state["attachments"][0]["data"]).decode()
    assert "BEGIN:VCALENDAR" in calendar and "END:VCALENDAR" in calendar


def test_voice_transcription_route_passes_upload_to_groq(monkeypatch):
    from frontend import server

    monkeypatch.setattr(server.voice, "transcribe_ex", lambda audio, filename, router: ("I like telling stories", None))
    client = TestClient(app)
    sid = client.get("/api/session").json()["session_id"]
    response = client.post("/api/transcribe", data={"session_id": sid}, files={"audio": ("answer.webm", b"test-audio", "audio/webm")})
    assert response.status_code == 200 and response.json() == {"text": "I like telling stories"}


def test_frontend_rejects_expired_sessions_and_long_messages():
    client = TestClient(app)
    response = client.post("/api/message", json={"session_id": "not-a-session", "text": "hello"})
    assert response.status_code == 404
    opened = client.get("/api/session").json()
    response = client.post("/api/message", json={"session_id": opened["session_id"], "text": "x" * 4001})
    assert response.status_code == 422
