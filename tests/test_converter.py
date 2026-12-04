import io

import pytest

from src import converter


def _toml(tmp_path, text):
    path = tmp_path / "in.toml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _fake_convert(monkeypatch, fn):
    monkeypatch.setattr(converter, "_convert_one", fn)


def test_root_level_urls_create_output_dir(tmp_path, monkeypatch):
    _fake_convert(monkeypatch, lambda url: (f"# {url}", "title"))
    toml_file = _toml(tmp_path, 'urls = ["https://a.example/1", "https://a.example/2"]')
    out = str(tmp_path / "out")
    stats = converter.convert_urls_from_toml(toml_file, out)
    assert stats == {"total": 2, "failed": 0}
    assert (tmp_path / "out" / "title.md").read_text(encoding="utf-8") == "# https://a.example/1"
    assert (tmp_path / "out" / "title_1.md").exists()


def test_nested_numeric_prefix_and_merge(tmp_path, monkeypatch):
    _fake_convert(monkeypatch, lambda url: (f"content of {url}", url.rsplit("/", 1)[-1]))
    text = (
        "[news.tech]\n"
        'urls = ["https://a.example/one", "https://a.example/two", "https://a.example/three"]\n'
    )
    out = str(tmp_path / "out")
    stats = converter.convert_urls_from_toml(
        _toml(tmp_path, text), out, numeric_prefix=True, merge_folders=True
    )
    assert stats == {"total": 3, "failed": 0}
    folder = tmp_path / "out" / "news" / "tech"
    assert sorted(p.name for p in folder.iterdir()) == ["1_one.md", "2_two.md", "3_three.md"]
    merged = (tmp_path / "out" / "news" / "tech.md").read_text(encoding="utf-8")
    expected = "\n\n---\n\n".join(
        f"content of https://a.example/{name}" for name in ("one", "two", "three")
    )
    assert merged == expected


def test_numeric_prefix_width_scales(tmp_path, monkeypatch):
    _fake_convert(monkeypatch, lambda url: ("x", "page"))
    urls = ", ".join(f'"https://a.example/{i}"' for i in range(10))
    out = str(tmp_path / "out")
    converter.convert_urls_from_toml(_toml(tmp_path, f"urls = [{urls}]"), out, numeric_prefix=True)
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names[0] == "01_page.md"
    assert names[-1] == "10_page.md"


def test_root_merge_stays_inside_output_root(tmp_path, monkeypatch):
    _fake_convert(monkeypatch, lambda url: ("root content", "page"))
    out = str(tmp_path / "out")
    converter.convert_urls_from_toml(
        _toml(tmp_path, 'urls = ["https://a.example/1"]'), out, merge_folders=True
    )
    assert (tmp_path / "out" / "merged.md").read_text(encoding="utf-8") == "root content"
    assert not (tmp_path / "out.md").exists()


def test_failures_and_progress_in_toml_order(tmp_path, monkeypatch):
    def fake(url):
        if "bad" in url:
            raise RuntimeError("boom")
        return ("ok", "page")

    _fake_convert(monkeypatch, fake)
    text = 'urls = ["https://ok.example/1", "https://bad.example/x", "https://ok.example/2"]'
    out = str(tmp_path / "out")
    warnings, progress = [], []
    stats = converter.convert_urls_from_toml(
        _toml(tmp_path, text),
        out,
        warning_callback=lambda url, e: warnings.append((url, str(e))),
        progress_callback=lambda done, total: progress.append((done, total)),
    )
    assert stats == {"total": 3, "failed": 1}
    assert warnings == [("https://bad.example/x", "boom")]
    assert progress[-1] == (3, 3)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["page.md", "page_1.md"]


def test_failure_without_callback_raises(tmp_path, monkeypatch):
    def fake(url):
        raise RuntimeError("boom")

    _fake_convert(monkeypatch, fake)
    with pytest.raises(RuntimeError, match="boom"):
        converter.convert_urls_from_toml(
            _toml(tmp_path, 'urls = ["https://a.example/1"]'), str(tmp_path / "out")
        )


def test_malicious_category_keys_are_sanitized(tmp_path, monkeypatch):
    _fake_convert(monkeypatch, lambda url: ("x", "f"))
    text = (
        '["../escape"]\nurls = ["https://a.example/1"]\n\n'
        '["C:\\\\evil"]\nurls = ["https://a.example/2"]\n\n'
        '["/tmp/evil"]\nurls = ["https://a.example/3"]\n'
    )
    out = str(tmp_path / "out")
    converter.convert_urls_from_toml(_toml(tmp_path, text), out)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "C__evil",
        "_escape",
        "_tmp_evil",
    ]
    # Nothing was written outside the output root.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["in.toml", "out"]


def test_non_string_url_entry_warns(tmp_path, monkeypatch):
    monkeypatch.setattr(converter, "_convert_url_with", lambda md, url: ("never", "used"))
    warnings = []
    stats = converter.convert_urls_from_toml(
        _toml(tmp_path, "urls = [123]"),
        str(tmp_path / "out"),
        warning_callback=lambda url, e: warnings.append((url, str(e))),
    )
    assert stats == {"total": 1, "failed": 1}
    assert "Invalid URL entry" in warnings[0][1]


def test_empty_toml(tmp_path):
    stats = converter.convert_urls_from_toml(_toml(tmp_path, ""), str(tmp_path / "out"))
    assert stats == {"total": 0, "failed": 0}


def test_convert_stream_markdown():
    content, title = converter.convert_stream(io.BytesIO(b"# Hello\n\nWorld"), "doc.md")
    assert "Hello" in content
    assert title == "doc"


def test_convert_file_txt(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("plain text content", encoding="utf-8")
    content, title = converter.convert_file(str(path))
    assert "plain text content" in content
    assert title == "sample"
