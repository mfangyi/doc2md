from urllib.parse import urljoin, urlparse

import toml
from bs4 import BeautifulSoup

from .http import fetch_url


def extract_links(url, deduplicate_and_sort=True):
    """Extracts the page title and all absolute hyperlinks from the given URL.

    If deduplicate_and_sort is True, the links are returned as sorted unique links.
    If False, links are returned in order of appearance with consecutive duplicates removed.
    """
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    response = fetch_url(url)
    soup = BeautifulSoup(response.content, "html.parser")

    # Extract page title (get_text handles titles containing child tags).
    title = soup.title.get_text().strip() if soup.title else ""
    if not title:
        title = urlparse(url).netloc

    # Extract links
    links = []
    for a in soup.find_all("a", href=True):
        full_url = urljoin(url, a["href"])
        parsed = urlparse(full_url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            clean_url = full_url.split("#")[0]
            if clean_url:
                links.append(clean_url)

    if deduplicate_and_sort:
        return title, sorted(set(links))

    cleaned_links = []
    for link in links:
        if not cleaned_links or link != cleaned_links[-1]:
            cleaned_links.append(link)
    return title, cleaned_links


def _toml_quote(value):
    """Returns a properly escaped TOML basic string using the toml encoder."""
    return toml.dumps({"v": value}).strip().split("=", 1)[1].strip()


def format_toml(title, links):
    """Formats title and links in the same style as the app's TOML template.

    One URL per line with 4-space indentation and trailing commas, matching
    template.toml. Keys and strings are escaped by the toml encoder.
    """
    header = toml.dumps({title or "links": {}}).strip()
    lines = [header, "urls = ["]
    lines.extend(f"    {_toml_quote(url)}," for url in links)
    lines.append("]")
    return "\n".join(lines) + "\n"
