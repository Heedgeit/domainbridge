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


def test_frontend_rejects_expired_sessions_and_long_messages():
    client = TestClient(app)
    response = client.post("/api/message", json={"session_id": "not-a-session", "text": "hello"})
    assert response.status_code == 404
    opened = client.get("/api/session").json()
    response = client.post("/api/message", json={"session_id": opened["session_id"], "text": "x" * 4001})
    assert response.status_code == 422
