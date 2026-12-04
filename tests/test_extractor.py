import tomllib
from unittest.mock import MagicMock, patch

from src.extractor import extract_links, format_toml

HTML = """<html><head><title>  My Page  </title></head><body>
<a href="/a">A</a>
<a href="b">B</a>
<a href="#frag">Fragment</a>
<a href="https://other.com/x#section">X</a>
<a href="mailto:foo@bar.com">Mail</a>
<a href="javascript:void(0)">JS</a>
<a href="/a">A again</a>
</body></html>"""


def _response(html, url="https://example.com/page"):
    resp = MagicMock()
    resp.content = html.encode("utf-8")
    resp.url = url
    return resp


def test_extract_links_dedup_and_sort():
    with patch("src.extractor.fetch_url", return_value=_response(HTML)):
        title, links = extract_links("https://example.com/page")
    assert title == "My Page"
    assert links == [
        "https://example.com/a",
        "https://example.com/b",
        "https://example.com/page",
        "https://other.com/x",
    ]


def test_extract_links_order_mode():
    with patch("src.extractor.fetch_url", return_value=_response(HTML)):
        _, links = extract_links("https://example.com/page", deduplicate_and_sort=False)
    assert links == [
        "https://example.com/a",
        "https://example.com/b",
        "https://example.com/page",
        "https://other.com/x",
        "https://example.com/a",
    ]


def test_extract_links_adds_scheme():
    with patch("src.extractor.fetch_url", return_value=_response(HTML)) as mock_fetch:
        extract_links("example.com/page")
    mock_fetch.assert_called_once_with("https://example.com/page")


def test_extract_links_title_fallback():
    html = "<html><body><a href='/x'>X</a></body></html>"
    with patch("src.extractor.fetch_url", return_value=_response(html)):
        title, _ = extract_links("https://example.com/page")
    assert title == "example.com"


def test_format_toml_roundtrip_special_chars():
    title = 'News "Daily" \\ Tech.中文'
    links = ['https://example.com/a?q="x"&y=\\z', "https://example.com/中文"]
    data = tomllib.loads(format_toml(title, links))
    assert data[title]["urls"] == links


def test_format_toml_dotted_title_is_single_key():
    data = tomllib.loads(format_toml("example.com", ["https://example.com/"]))
    assert data == {"example.com": {"urls": ["https://example.com/"]}}


def test_format_toml_empty_title():
    data = tomllib.loads(format_toml("", ["https://example.com/"]))
    assert data == {"links": {"urls": ["https://example.com/"]}}


def test_extract_links_title_entities_and_whitespace():
    html = "<html><head><title>  A &amp; B  </title></head><body></body></html>"
    with patch("src.extractor.fetch_url", return_value=_response(html)):
        title, links = extract_links("https://example.com/page")
    assert title == "A & B"
    assert links == []


def test_format_toml_matches_template_style():
    text = format_toml("news", ["https://example.com/a", "https://example.com/b"])
    assert text == (
        '[news]\nurls = [\n    "https://example.com/a",\n    "https://example.com/b",\n]\n'
    )


def test_format_toml_empty_links():
    text = format_toml("T", [])
    assert text == "[T]\nurls = [\n]\n"
    assert tomllib.loads(text) == {"T": {"urls": []}}


def test_format_toml_quotes_keys_with_spaces():
    text = format_toml("My Title", [])
    assert text.startswith('["My Title"]\n')
    assert tomllib.loads(text) == {"My Title": {"urls": []}}
