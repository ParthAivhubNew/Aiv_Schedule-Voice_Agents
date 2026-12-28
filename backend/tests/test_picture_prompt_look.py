"""The look reaches the picture engine: first in the prompt, never cut off, in the right shape and quality (no database)."""
from app.services import post_writer as P


def test_photos_are_the_default_and_the_look_comes_first():
    out = P.finish_prompt("A baker scoring a loaf", "")
    assert out.startswith(P.IMAGE_STYLES["editorial"]) and "A baker scoring a loaf." in out and out.endswith(P.NO_TEXT)
    assert P.finish_prompt("Style: ink sketch. A loaf", "editorial").count("Style:") == 1


async def test_a_custom_endpoint_gets_the_whole_prompt_a_tall_shape_and_high_quality(monkeypatch):
    sent = {}

    class Reply:
        status_code, text = 200, ""

        def json(self):
            return {"data": [{"url": "https://pics.test/a.png"}]}

    class Client:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def post(self, _url, headers=None, json=None):
            sent.update(json)
            return Reply()

    async def creds(**_kw):
        return {"provider": "custom", "api_key": "k", "model": "gpt-image-x", "base_url": "https://ai.test/v1/images/generations"}

    monkeypatch.setattr(P, "resolve_image_credentials", creds)
    monkeypatch.setattr(P.httpx, "AsyncClient", Client)
    res = await P._generate_image_with_provider("A long scene " * 100, style="cinematic", aspect_ratio="4:5", quality="high")
    assert res["status"] == "ok"
    assert sent["prompt"].startswith(P.IMAGE_STYLES["cinematic"]) and sent["prompt"].endswith(P.NO_TEXT)
    assert sent["size"] == "1024x1536" and sent["quality"] == "high"
