from charset_normalizer import from_bytes
from markitdown import DocumentConverterResult
from markitdown.converters import HtmlConverter, PlainTextConverter

_patches_applied = False

DETECTION_SAMPLE_BYTES = 1024 * 1024  # 1 MB


def _detect_encoding(data):
    """Best-effort charset detection on a bounded sample; None if undetectable."""
    if not data:
        return None
    detected = from_bytes(data[:DETECTION_SAMPLE_BYTES]).best()
    return detected.encoding if detected is not None else None


def _robust_decode(data):
    """Decodes bytes as UTF-8 first, then via detection; never produces "None"."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        encoding = _detect_encoding(data) or "utf-8"
        try:
            return data.decode(encoding, errors="replace")
        except LookupError:
            return data.decode("utf-8", errors="replace")


def apply_patches():
    """Applies patches to MarkItDown's default converters to handle encoding issues."""
    global _patches_applied
    if _patches_applied:
        return

    # Patch PlainTextConverter:
    # - Without an explicit charset, upstream does str(from_bytes(...).best()),
    #   which yields the literal string "None" when detection fails. Decode
    #   UTF-8 first (fast path) and fall back to bounded detection instead.
    # - With a wrong explicit charset, upstream raises UnicodeDecodeError;
    #   fall back to the same robust decoding.
    _original_plaintext_convert = PlainTextConverter.convert

    def _patched_plaintext_convert(self, file_stream, stream_info, **kwargs):
        if not stream_info.charset:
            pos = file_stream.tell()
            data = file_stream.read()
            file_stream.seek(pos)
            return DocumentConverterResult(markdown=_robust_decode(data))
        try:
            return _original_plaintext_convert(self, file_stream, stream_info, **kwargs)
        except UnicodeDecodeError:
            file_stream.seek(0)
            return DocumentConverterResult(markdown=_robust_decode(file_stream.read()))

    PlainTextConverter.convert = _patched_plaintext_convert

    # Patch HtmlConverter to re-detect encoding from a bounded sample, fixing
    # wrong guesses based on MarkItDown's first-4KB preview (e.g. Debian docs).
    _original_html_convert = HtmlConverter.convert

    def _patched_html_convert(self, file_stream, stream_info, **kwargs):
        pos = file_stream.tell()
        content = file_stream.read()
        file_stream.seek(pos)

        detected_encoding = _detect_encoding(content)
        if detected_encoding and detected_encoding != stream_info.charset:
            stream_info = stream_info.copy_and_update(charset=detected_encoding)

        return _original_html_convert(self, file_stream, stream_info, **kwargs)

    HtmlConverter.convert = _patched_html_convert
    _patches_applied = True
