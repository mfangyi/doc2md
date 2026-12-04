from unittest.mock import MagicMock, patch

import pytest
import requests

from src import http


def _response(status_code=200, body=b"hello", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers if headers is not None else {}
    resp.iter_content.return_value = iter([body])
    resp.raise_for_status.return_value = None
    return resp


def _public_dns(host, port):
    return [(2, 1, 6, "", ("93.184.216.34", 0))]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "file:///proc/self/environ",
        "data:text/plain,hello",
        "ftp://example.com/file",
        "gopher://example.com/",
    ],
)
def test_rejects_non_http_schemes(url):
    with patch.object(http.requests, "get") as mock_get:
        with pytest.raises(http.FetchError):
            http.fetch_url(url)
        mock_get.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://foo.localhost/",
        "http://printer.local/",
        "http://db.internal/",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://0.0.0.0/",
    ],
)
def test_blocks_internal_targets(url):
    with patch.object(http.requests, "get") as mock_get:
        with pytest.raises(http.FetchError):
            http.fetch_url(url)
        mock_get.assert_not_called()


def test_blocks_hostname_resolving_to_private_ip():
    with (
        patch.object(http.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("10.1.2.3", 0))]),
        patch.object(http.requests, "get") as mock_get,
    ):
        with pytest.raises(http.FetchError):
            http.fetch_url("https://internal.example.com/")
        mock_get.assert_not_called()


def test_unresolvable_host():
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=http.socket.gaierror("nope")),
        patch.object(http.requests, "get") as mock_get,
    ):
        with pytest.raises(http.FetchError, match="Cannot resolve"):
            http.fetch_url("https://nonexistent.invalid/")
        mock_get.assert_not_called()


def test_fetch_success_buffers_response():
    resp = _response(body=b"page body")
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=resp) as mock_get,
    ):
        result = http.fetch_url("https://example.com/page")
    assert result is resp
    assert resp._content == b"page body"
    assert resp._content_consumed is True
    kwargs = mock_get.call_args.kwargs
    assert kwargs["timeout"] == http.TIMEOUT
    assert kwargs["allow_redirects"] is False
    assert kwargs["stream"] is True


def test_redirect_hop_is_revalidated():
    redirect = _response(status_code=302, headers={"Location": "http://127.0.0.1/admin"})
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=redirect) as mock_get,
    ):
        with pytest.raises(http.FetchError):
            http.fetch_url("https://example.com/start")
    assert mock_get.call_count == 1


def test_redirect_chain_followed():
    redirect = _response(status_code=302, headers={"Location": "https://example.com/final"})
    final = _response(body=b"final content")
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", side_effect=[redirect, final]),
    ):
        result = http.fetch_url("https://example.com/start")
    assert result._content == b"final content"


def test_too_many_redirects():
    redirect = _response(status_code=302, headers={"Location": "https://example.com/loop"})
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=redirect) as mock_get,
    ):
        with pytest.raises(http.FetchError, match="Too many redirects"):
            http.fetch_url("https://example.com/start")
    assert mock_get.call_count == http.MAX_REDIRECTS + 1


def test_size_cap_enforced_while_streaming(monkeypatch):
    monkeypatch.setattr(http, "MAX_DOWNLOAD_BYTES", 10)
    resp = _response(body=b"x" * 11)
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=resp),
    ):
        with pytest.raises(http.FetchError, match="too large"):
            http.fetch_url("https://example.com/big")


def test_content_length_precheck(monkeypatch):
    monkeypatch.setattr(http, "MAX_DOWNLOAD_BYTES", 10)
    resp = _response(headers={"Content-Length": "999"})
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=resp),
    ):
        with pytest.raises(http.FetchError, match="too large"):
            http.fetch_url("https://example.com/big")
    resp.iter_content.assert_not_called()


def test_http_error_propagates():
    resp = _response(status_code=404)
    resp.raise_for_status.side_effect = requests.HTTPError("404 Client Error")
    with (
        patch.object(http.socket, "getaddrinfo", side_effect=_public_dns),
        patch.object(http.requests, "get", return_value=resp),
    ):
        with pytest.raises(requests.HTTPError):
            http.fetch_url("https://example.com/missing")
