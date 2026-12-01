"""Recovery from Groq's 'Failed to generate JSON' (400 json_validate_failed)."""
import httpx
import pytest
from openai import BadRequestError

from app.llm import provider


def _json_failure(failed_generation: str = "") -> BadRequestError:
    body = {"error": {"message": "Failed to generate JSON. Please adjust your prompt.",
                      "type": "invalid_request_error", "code": "json_validate_failed",
                      "failed_generation": failed_generation}}
    response = httpx.Response(400, json=body,
                              request=httpx.Request("POST", "https://api.groq.com/x"))
    return BadRequestError(body["error"]["message"], response=response, body=body)


class FakeClient:
    """Plays back a scripted sequence of errors / replies and records each call."""
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item

        class Msg:
            content = item

        class Choice:
            message = Msg

        class Resp:
            choices = [Choice]
        return Resp


@pytest.fixture
def fake(monkeypatch):
    def install(script):
        client = FakeClient(script)
        monkeypatch.setattr(provider, "_client", lambda: client)
        monkeypatch.setenv("GROQ_API_KEY", "test")
        return client
    return install


def test_salvages_nearly_valid_failed_generation(fake):
    client = fake([_json_failure('```json\n{"roast": []}\n``` hope that helps')])
    out = provider.chat([{"role": "user", "content": "x"}], json_mode=True)
    assert provider.extract_json(out) == {"roast": []} and len(client.calls) == 1


def test_retries_then_falls_back_to_plain_mode(fake):
    client = fake([_json_failure("not json"), _json_failure(""), '{"ok": true}'])
    out = provider.chat([{"role": "user", "content": "x"}], json_mode=True)
    assert provider.extract_json(out) == {"ok": True}
    assert "response_format" in client.calls[0] and "response_format" in client.calls[1]
    assert "response_format" not in client.calls[2]  # third try: plain mode


def test_raises_after_all_attempts_fail(fake):
    fake([_json_failure(), _json_failure(), _json_failure()])
    with pytest.raises(BadRequestError):
        provider.chat([{"role": "user", "content": "x"}], json_mode=True)


def test_other_bad_requests_are_not_retried(fake):
    response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com/x"))
    client = fake([BadRequestError("model not found", response=response, body={})])
    with pytest.raises(BadRequestError):
        provider.chat([{"role": "user", "content": "x"}], json_mode=True)
    assert len(client.calls) == 1


def test_plain_mode_unchanged(fake):
    client = fake(["hello"])
    assert provider.chat([{"role": "user", "content": "x"}]) == "hello"
    assert "response_format" not in client.calls[0]
