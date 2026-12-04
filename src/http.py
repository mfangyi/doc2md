"""Guarded HTTP fetching shared by URL conversion and link extraction.

Enforces an http/https scheme allowlist, blocks internal addresses (with
per-hop redirect validation), applies timeouts, and caps response size.
"""

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import requests

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB
TIMEOUT = (10, 30)  # (connect, read) seconds
MAX_REDIRECTS = 5
_CHUNK_SIZE = 64 * 1024

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
)

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal")


class FetchError(ValueError):
    """Raised when a URL is rejected by safety checks or exceeds limits."""


def _is_blocked_ip(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _validate_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise FetchError("Only http:// and https:// URLs are supported.")
    host = parsed.hostname
    if not host:
        raise FetchError("URL has no host.")
    hostname = host.lower().rstrip(".")
    if hostname == "localhost" or hostname.endswith(_BLOCKED_HOST_SUFFIXES):
        raise FetchError(f"Blocked host: {host}")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass  # Not an IP literal: resolve and check every address below.
    else:
        if _is_blocked_ip(hostname):
            raise FetchError(f"Blocked address: {host}")
        return
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as e:
        raise FetchError(f"Cannot resolve host: {host}") from e
    for info in infos:
        if _is_blocked_ip(info[4][0]):
            raise FetchError(f"Blocked address for host {host}: {info[4][0]}")


def fetch_url(url):
    """Fetch a URL with safety checks and return a fully buffered Response.

    The body is pre-read with the size cap enforced, so the result can be
    passed to MarkItDown.convert_response() or BeautifulSoup without further
    network access. Redirects are followed manually (max MAX_REDIRECTS hops)
    and every hop is re-validated.
    """
    current = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        _validate_url(current)
        response = requests.get(
            current,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        if response.status_code in _REDIRECT_STATUSES:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise FetchError(f"Redirect without a Location header: {current}")
            current = urljoin(current, location)
            continue

        try:
            response.raise_for_status()
        except requests.HTTPError:
            response.close()
            raise

        limit_mb = MAX_DOWNLOAD_BYTES // (1024 * 1024)
        content_length = response.headers.get("Content-Length", "")
        if content_length.isdigit() and int(content_length) > MAX_DOWNLOAD_BYTES:
            response.close()
            raise FetchError(f"Response too large (limit {limit_mb} MB): {url}")

        buffer = bytearray()
        for chunk in response.iter_content(_CHUNK_SIZE):
            buffer.extend(chunk)
            if len(buffer) > MAX_DOWNLOAD_BYTES:
                response.close()
                raise FetchError(f"Response too large (limit {limit_mb} MB): {url}")
        response._content = bytes(buffer)
        response._content_consumed = True
        response.close()
        return response

    raise FetchError(f"Too many redirects (limit {MAX_REDIRECTS}): {url}")
