from core.llm import ChatProvider


class CapturingRouter:
    def __init__(self):
        self.system = ""

    def chat(self, system, user, **kwargs):
        self.system = system
        return "You mentioned enjoying the hands-on repairs. What part of figuring out what was wrong felt most satisfying?"


def test_story_followup_reflects_a_detail_and_asks_one_open_question():
    router = CapturingRouter()
    provider = ChatProvider(router)
    answer = provider.story_followup("I liked helping repair the old radio at home.")
    assert "hands-on repairs" in answer
    assert answer.count("?") == 1
    assert "concrete, non-sensitive detail" in router.system
    assert "Do not infer ability" in router.system
