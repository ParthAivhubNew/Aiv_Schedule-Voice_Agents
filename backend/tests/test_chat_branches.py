from app.api import enrichment as E


def test_a_pick_and_its_other_answers_are_kept():
    m = {"role": "assistant", "choices": [{"id": "x"}], "picked": "x", "base": {"state": {}}, "branches": {"y": {"tail": [{"id": "1", "text": "hi"}]}}}
    out = E._cards(m)
    assert out["picked"] == "x" and out["branches"]["y"]["tail"][0]["text"] == "hi" and "base" in out


def test_too_big_drops_the_other_answers_first_and_keeps_the_chat():
    big = [{"id": str(i), "text": "x" * 1000} for i in range(200)]
    m = {"role": "assistant", "choices": [{"id": "x"}], "picked": "x", "branches": {"y": {"tail": big}}, "steps": [{"label": "a"}]}
    out = E._cards(m)
    assert "branches" not in out and out["picked"] == "x" and out["choices"] and "cards_lost" not in out
