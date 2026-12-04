"""Offline UI interaction tests using Streamlit's AppTest framework.

Network-dependent converters are mocked; the real fetch/convert path is
covered by the unit tests in this suite.
"""

from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

import src.converter as conv
import src.extractor as ext


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(
        conv, "convert_url", lambda url: ("# Mocked\n\ncontent for " + url, "Mocked_Title")
    )
    monkeypatch.setattr(
        ext,
        "extract_links",
        lambda url, deduplicate_and_sort=True: (
            "Mocked Page",
            ["https://a.example/1", "https://a.example/2", "https://a.example/3"],
        ),
    )


APP_PATH = Path(__file__).resolve().parent.parent / "streamlit_app.py"


def _app():
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def test_buttons_visible_and_disabled_without_input():
    at = _app()
    labels = [b.label for b in at.button]
    assert labels == ["Convert File", "Convert URL", "Convert TOML", "Extract Hyperlinks"]
    assert all(b.disabled for b in at.button)


def test_url_result_lifecycle():
    at = _app()
    at.text_input[0].input("https://example.com")
    at.run()
    assert not at.button[1].disabled
    at.button[1].click()
    at.run()
    assert not at.exception
    assert "url_result" in at.session_state
    assert len(at.text_area) == 1

    # Result and edits survive reruns (e.g. download-button clicks).
    at.run()
    assert len(at.text_area) == 1
    at.text_area[0].input("edited content")
    at.run()
    assert at.session_state["url_md_text"] == "edited content"

    # Changing the URL hides the stale result.
    at.text_input[0].input("https://example.com/other")
    at.run()
    assert len(at.text_area) == 0

    # Clearing the input disables the button again.
    at.text_input[0].input("")
    at.run()
    assert at.button[1].disabled


def test_extract_flow_renders_dataframe():
    at = _app()
    at.text_input[1].input("https://www.iana.org/help/example-domains")
    at.run()
    at.button[3].click()
    at.run()
    assert not at.exception
    assert len(at.dataframe) == 1
    assert list(at.dataframe[0].value.columns) == ["Link"]
    assert len(at.session_state["extract_result"]["links"]) == 3


def test_timeout_error_is_friendly(monkeypatch):
    def raise_timeout(url):
        raise requests.exceptions.Timeout("timed out")

    monkeypatch.setattr(conv, "convert_url", raise_timeout)
    at = _app()
    at.text_input[0].input("https://example.com/slow")
    at.run()
    at.button[1].click()
    at.run()
    assert any("took too long" in e.value for e in at.error)
