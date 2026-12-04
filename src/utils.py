import re
from urllib.parse import urlparse

MAX_FILENAME_LENGTH = 100

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_INVALID_CHARS = re.compile(r'[\\/:*?"<>|\s]')
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def clean_filename(filename):
    """Cleans a string into a safe cross-platform filename component.

    Removes control characters, replaces invalid characters with underscores,
    strips leading/trailing dots and spaces, truncates to MAX_FILENAME_LENGTH,
    and prefixes Windows reserved device names. Empty results become "untitled".
    """
    name = _CONTROL_CHARS.sub("", filename).strip(" .")
    name = _INVALID_CHARS.sub("_", name)
    name = name[:MAX_FILENAME_LENGTH].rstrip(" .")
    if not name:
        return "untitled"
    if name.split(".")[0].upper() in _WINDOWS_RESERVED:
        name = f"_{name}"
    return name


def generate_filename_from_url(url):
    """Generates a base filename from a URL path."""
    path = urlparse(url).path.strip("/")
    parts = [p for p in path.split("/") if p]
    return f"{parts[-2]}_{parts[-1]}" if len(parts) >= 2 else (parts[0] if parts else "untitled")


def generate_unique_filename(base_filename, existing_files):
    """Generates a unique filename within a set of existing filenames."""
    counter = 1
    unique_filename = base_filename
    while unique_filename in existing_files:
        unique_filename = f"{base_filename}_{counter}"
        counter += 1
    existing_files.add(unique_filename)
    return unique_filename
