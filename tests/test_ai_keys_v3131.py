"""v3.13.1: the server OPENAI_API_KEY powers only the Close Assistant; the mapper uses a visitor-entered key."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vat_mapper import llm
from vat_mapper.automap import suggest_with_llm
from vat_mapper.close import ai as AI
from vat_mapper.close.texts import ui
from vat_mapper.llm import FallbackLlmClient, MockLlmClient, build_llm_client

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def _server_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "server-key")
    monkeypatch.setattr(AI, "GLOBAL", AI.GlobalLimiter())


def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(APP, default_timeout=90).run()


def _captions(at):
    return "\n".join(c.value for c in at.caption)


def _open_assistant(lang="en"):
    at = _app()
    if lang == "pl":
        at.radio(key="lang_radio").set_value("PL").run()
    at.button(key="open_assistant").click().run()
    assert not at.exception
    return at


def _open_country(at, country="PL"):
    return [b for b in at.button if b.label.endswith(f" {country}") or b.label == f"Open {country}"][0].click().run()


# ------------------------------------------------------------ assistant caption
@pytest.mark.parametrize("lang", ["en", "pl"])
def test_server_key_caption_is_privacy_only(lang):
    at = _open_assistant(lang)
    caps = _captions(at)
    assert any("AI mode" in i.value or "Tryb AI" in i.value for i in at.info)
    assert ui("ai_privacy", lang) in caps
    assert ui("ai_key_help", lang) not in caps
    assert "browser session" not in caps and "sesji przeglądarki" not in caps


def test_visitor_key_caption_keeps_session_wording():
    at = _app()
    at.session_state["cl_state"] = {"section": "guide", "preset": "generic", "src": "sample", "uploads": {}, "maps": {},
                                   "answer": None, "ai": {"used": 0}, "gen": 0, "vkey": "visitor-key"}
    import os as _os
    _os.environ.pop("OPENAI_API_KEY", None)
    at.button(key="open_assistant").click().run()
    assert not at.exception
    assert ui("ai_key_help", "en") in _captions(at)


def test_ai_answer_shows_readable_tool_names(monkeypatch):
    monkeypatch.setattr(AI, "_openai", lambda cfg, s, u: '{"calls": [{"tool": "close", "args": {"company": "DE01"}}]}')
    at = _open_assistant()
    at.text_input(key="cl_ai_q").set_value("Is DE01 ready to close?")
    [b for b in at.button if b.label == "Send"][0].click().run()
    assert not at.exception
    caps = _captions(at)
    assert "Month-end close (DE01)" in caps and "`close`" not in caps
    md = "\n".join(m.value for m in at.markdown)
    assert "Is DE01 ready to close?" in md


def test_empty_ai_request_shows_hint():
    at = _open_assistant()
    [b for b in at.button if b.label == "Send"][0].click().run()
    assert not at.exception and ui("ai_empty", "en") in _captions(at)


# ------------------------------------------------------------ mapper
def test_build_client_without_env_key_is_mock():
    assert build_llm_client("openai", allow_env_key=False).mode == "MOCK"
    assert build_llm_client("auto", allow_env_key=False).mode == "MOCK"
    assert build_llm_client("openai", api_key="visitor", allow_env_key=False).mode == "OPENAI"


def test_cli_still_uses_env_key():
    assert build_llm_client("openai").mode == "OPENAI"
    assert build_llm_client("auto").mode == "OPENAI"


def test_automap_ignores_env_key_when_not_allowed(monkeypatch):
    import openai

    def boom(*a, **k):
        raise AssertionError("OpenAI must not be called")
    monkeypatch.setattr(openai, "OpenAI", boom)
    assert suggest_with_llm(["a"], "invoice", "x", allow_env_key=False) == {}


def test_mapper_advanced_does_not_use_server_key():
    at = _open_country(_app())
    at.radio(key="llm_mode_radio").set_value("OpenAI (real model)").run()
    assert not at.exception
    texts = "\n".join([c.value for c in at.caption] + [s.value for s in at.success] + [w.value for w in at.warning]
                      + [t.label for t in at.text_input])
    assert "An API key is available." not in texts and ".env" not in texts
    assert "Paste your own OpenAI API key" in texts
    [b for b in at.button if b.label in {"Use sample data"}][0].click().run()
    [b for b in at.button if "Map tax codes" in b.label][0].click().run()
    assert not at.exception and not at.error
    assert at.session_state["run"]["mode"] == "MOCK" and at.session_state["run"]["ai_no_key"]
    assert any("Mock mode" in w.value for w in at.warning)


def test_mapper_visitor_key_failure_falls_back(monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError("401 missing_scope")
    monkeypatch.setattr(llm.OpenAiLlmClient, "suggest", boom)
    at = _open_country(_app())
    at.radio(key="llm_mode_radio").set_value("OpenAI (real model)").run()
    at.text_input(key="api_key_input").set_value("visitor-bad").run()
    assert any("Your API key will be used" in s.value for s in at.success)
    [b for b in at.button if b.label in {"Use sample data"}][0].click().run()
    [b for b in at.button if "Map tax codes" in b.label][0].click().run()
    assert not at.exception and not at.error
    run = at.session_state["run"]
    assert run["mode"] == "MOCK" and run["ai_fallback"]
    assert any("Mock mode (rules)" in w.value for w in at.warning)


def test_fallback_client_switches_to_mock():
    class Bad(MockLlmClient):
        mode = "OPENAI"

        def suggest(self, *a, **k):
            raise RuntimeError("down")
    c = FallbackLlmClient(Bad())
    assert isinstance(c, FallbackLlmClient) and c.mode == "OPENAI"
