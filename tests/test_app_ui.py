"""Offline UI interaction tests using Streamlit's AppTest framework.

Network-dependent converters are mocked; the real fetch/convert path is
covered by the unit tests in this suite.
"""

import os
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

import src.converter as conv
import src.extractor as ext

APP_PATH = Path(__file__).resolve().parent.parent / "streamlit_app.py"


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


def _app():
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def _btn(at, label):
    matches = [b for b in at.button if b.label == label]
    assert matches, f"button {label!r} not found; have {[b.label for b in at.button]}"
    return matches[0]


def _goto(at, section):
    at.segmented_control[0].set_value(section)
    at.run()
    assert not at.exception


def test_flat_navigation_and_disabled_buttons():
    at = _app()
    assert at.segmented_control[0].value == "file"
    assert [b.label for b in at.button] == ["Convert File"]
    assert _btn(at, "Convert File").disabled

    _goto(at, "url")
    assert _btn(at, "Convert URL").disabled

    _goto(at, "batch")
    assert at.pills[0].value == "upload"
    assert _btn(at, "Convert").disabled

    at.pills[0].set_value("extract")
    at.run()
    assert not at.exception
    assert _btn(at, "Extract Links").disabled
    assert _btn(at, "Convert").disabled


def test_url_result_lifecycle():
    at = _app()
    _goto(at, "url")
    at.text_input[0].input("https://example.com")
    at.run()
    assert not _btn(at, "Convert URL").disabled
    _btn(at, "Convert URL").click()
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
    assert _btn(at, "Convert URL").disabled


def test_batch_extract_feeds_pipeline(monkeypatch):
    captured = {}

    def fake_batch(
        toml_file,
        output_dir,
        warning_callback=None,
        numeric_prefix=False,
        merge_folders=False,
        progress_callback=None,
    ):
        with open(toml_file, encoding="utf-8") as f:
            captured["toml"] = f.read()
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, "page.md"), "w", encoding="utf-8") as f:
            f.write("mocked")
        if progress_callback:
            progress_callback(1, 1)
        return {"total": 1, "failed": 0}

    monkeypatch.setattr(conv, "convert_urls_from_toml", fake_batch)

    at = _app()
    _goto(at, "batch")
    at.pills[0].set_value("extract")
    at.run()
    at.text_input[0].input("https://news.example.com")
    at.run()
    _btn(at, "Extract Links").click()
    at.run()
    assert not at.exception

    # Extraction review UI, and the list feeds the pipeline without any handoff.
    assert len(at.dataframe) == 1
    assert list(at.dataframe[0].value.columns) == ["Link"]
    assert not _btn(at, "Convert 3 URLs").disabled

    _btn(at, "Convert 3 URLs").click()
    at.run()
    assert not at.exception, at.exception
    assert captured["toml"] == at.session_state["extract_result"]["toml"]
    assert "batch_result" in at.session_state
    assert at.session_state["batch_result"]["zip"]
    assert any(b.label == "Download All as ZIP" for b in at.download_button)


def test_batch_extraction_freshness():
    at = _app()
    _goto(at, "batch")
    at.pills[0].set_value("extract")
    at.run()
    at.text_input[0].input("https://news.example.com")
    at.run()
    _btn(at, "Extract Links").click()
    at.run()
    assert not _btn(at, "Convert 3 URLs").disabled

    # Changing the webpage URL invalidates the extracted list.
    at.text_input[0].input("https://news.example.com/other")
    at.run()
    assert len(at.dataframe) == 0
    assert _btn(at, "Convert").disabled


def test_timeout_error_is_friendly(monkeypatch):
    def raise_timeout(url):
        raise requests.exceptions.Timeout("timed out")

    monkeypatch.setattr(conv, "convert_url", raise_timeout)
    at = _app()
    _goto(at, "url")
    at.text_input[0].input("https://example.com/slow")
    at.run()
    _btn(at, "Convert URL").click()
    at.run()
    assert any("took too long" in e.value for e in at.error)
