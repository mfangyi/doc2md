import io

from markitdown import StreamInfo
from markitdown.converters import HtmlConverter, PlainTextConverter

from src import patch as patch_module
from src.patch import apply_patches


class _FakeDetection:
    def __init__(self, encoding):
        self._encoding = encoding

    def best(self):
        if self._encoding is None:
            return None
        return type("Best", (), {"encoding": self._encoding})()


def test_plaintext_uses_detected_encoding(monkeypatch):
    apply_patches()
    monkeypatch.setattr(patch_module, "from_bytes", lambda data: _FakeDetection("gbk"))
    result = PlainTextConverter().convert(io.BytesIO("中文内容".encode("gbk")), StreamInfo())
    assert result.markdown == "中文内容"


def test_plaintext_real_gbk_detection():
    apply_patches()
    text = "这是一个用于测试编码回退机制的中文文本。" * 8
    result = PlainTextConverter().convert(io.BytesIO(text.encode("gbk")), StreamInfo())
    assert "中文文本" in result.markdown
    assert "\ufffd" not in result.markdown


def test_plaintext_detection_none_never_returns_none_string(monkeypatch):
    apply_patches()
    monkeypatch.setattr(patch_module, "from_bytes", lambda data: _FakeDetection(None))
    result = PlainTextConverter().convert(io.BytesIO(b"\xff\xfe\xfa"), StreamInfo())
    assert result.markdown != "None"
    assert "\ufffd" in result.markdown


def test_plaintext_empty_stream():
    apply_patches()
    result = PlainTextConverter().convert(io.BytesIO(b""), StreamInfo())
    assert result.markdown == ""


def test_html_wrong_charset_is_corrected():
    apply_patches()
    html = "<html><head><title>测试标题</title></head><body><p>中文段落内容</p></body></html>"
    result = HtmlConverter().convert(io.BytesIO(html.encode("utf-8")), StreamInfo(charset="ascii"))
    assert "中文段落内容" in result.markdown
    assert result.title == "测试标题"


def test_html_detection_sample_is_capped(monkeypatch):
    apply_patches()
    seen = []
    real = patch_module.from_bytes

    def spy(data):
        seen.append(len(data))
        return real(data)

    monkeypatch.setattr(patch_module, "from_bytes", spy)
    big = b"<html><body>" + b"a" * (2 * 1024 * 1024) + b"</body></html>"
    HtmlConverter().convert(io.BytesIO(big), StreamInfo())
    assert seen
    assert max(seen) <= patch_module.DETECTION_SAMPLE_BYTES


def test_apply_patches_idempotent():
    apply_patches()
    apply_patches()
    result = PlainTextConverter().convert(io.BytesIO(b"hello"), StreamInfo())
    assert result.markdown == "hello"


def test_plaintext_wrong_explicit_charset():
    apply_patches()
    text = "这是一个用于测试编码回退机制的中文文本。" * 8
    result = PlainTextConverter().convert(
        io.BytesIO(text.encode("gbk")), StreamInfo(charset="utf-8")
    )
    assert "中文文本" in result.markdown
    assert "\ufffd" not in result.markdown
