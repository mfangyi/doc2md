import os
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed

from markitdown import MarkItDown, StreamInfo

from .http import fetch_url
from .patch import apply_patches
from .utils import clean_filename, generate_filename_from_url, generate_unique_filename

# Automatically apply encoding patches on import
apply_patches()

BATCH_MAX_WORKERS = 4

_md_instance = None
_thread_local = threading.local()


def _create_converter():
    return MarkItDown()


try:
    import streamlit as st

    @st.cache_resource
    def get_converter():
        """Returns the globally shared MarkItDown instance."""
        return _create_converter()

except ImportError:

    def get_converter():
        """Returns the globally shared MarkItDown instance."""
        global _md_instance
        if _md_instance is None:
            _md_instance = _create_converter()
        return _md_instance


def _get_thread_converter():
    """Per-thread instance for batch workers (no st.cache_resource off the main thread)."""
    if not hasattr(_thread_local, "md"):
        _thread_local.md = _create_converter()
    return _thread_local.md


def _convert_url_with(md, url):
    response = fetch_url(url)
    result = md.convert_response(response)
    title = result.title or generate_filename_from_url(url)
    return result.markdown, clean_filename(title)


def convert_url(url):
    """Converts a URL to Markdown and returns (content, clean_title)."""
    return _convert_url_with(get_converter(), url)


def convert_file(file_path):
    """Converts a local file to Markdown and returns (content, clean_title)."""
    result = get_converter().convert(file_path)
    title = result.title or os.path.splitext(os.path.basename(file_path))[0]
    return result.markdown, clean_filename(title)


def convert_stream(stream, filename):
    """Converts an in-memory file stream; filename provides type and title hints."""
    if stream.seekable():
        stream.seek(0)
    stream_info = StreamInfo(filename=filename, extension=os.path.splitext(filename)[1])
    result = get_converter().convert_stream(stream, stream_info=stream_info)
    title = result.title or os.path.splitext(os.path.basename(filename))[0]
    return result.markdown, clean_filename(title)


def _count_urls(data):
    total = 0
    if isinstance(data, dict):
        if isinstance(data.get("urls"), list):
            total += len(data["urls"])
        for key, value in data.items():
            if key != "urls" and isinstance(value, dict):
                total += _count_urls(value)
    return total


class _BatchContext:
    """Shared options and progress state for one batch run."""

    def __init__(
        self,
        output_root,
        executor,
        warning_callback=None,
        numeric_prefix=False,
        merge_folders=False,
        progress_callback=None,
        total=0,
    ):
        self.output_root = output_root
        self.executor = executor
        self.warning_callback = warning_callback
        self.numeric_prefix = numeric_prefix
        self.merge_folders = merge_folders
        self.progress_callback = progress_callback
        self.total = total
        self.done = 0
        self.failed = 0

    def tick(self):
        self.done += 1
        if self.progress_callback:
            self.progress_callback(self.done, self.total)


def _convert_one(url):
    if not isinstance(url, str):
        raise ValueError(f"Invalid URL entry (expected a string): {url!r}")
    return _convert_url_with(_get_thread_converter(), url)


def _write_merged_file(current_dir, output_root, ordered_contents):
    """Writes a directory's merged file without clobbering existing files."""
    if os.path.abspath(current_dir) == os.path.abspath(output_root):
        # Root-level merge must stay inside the output root so it lands in the ZIP.
        merged_path = os.path.join(current_dir, "merged.md")
    else:
        folder_name = os.path.basename(current_dir)
        parent_dir = os.path.dirname(current_dir)
        merged_path = os.path.join(parent_dir, f"{folder_name}.md")
    if os.path.exists(merged_path):
        base, ext = os.path.splitext(merged_path)
        counter = 1
        while os.path.exists(f"{base}_{counter}{ext}"):
            counter += 1
        merged_path = f"{base}_{counter}{ext}"
    with open(merged_path, "w", encoding="utf-8") as out_f:
        for idx, content in enumerate(ordered_contents):
            if idx > 0:
                out_f.write("\n\n---\n\n")
            out_f.write(content)


def _process_category(data, current_dir, ctx, existing_files_map):
    if not isinstance(data, dict):
        return

    urls = data.get("urls")
    if isinstance(urls, list) and urls:
        existing_files_map.setdefault(current_dir, set())
        width = len(str(len(urls)))

        # Convert concurrently, keeping results indexed by TOML order.
        futures = {ctx.executor.submit(_convert_one, url): i for i, url in enumerate(urls)}
        results = [None] * len(urls)
        for future in as_completed(futures):
            i = futures[future]
            try:
                results[i] = future.result()
            except Exception as e:
                results[i] = e
            ctx.tick()

        # Write files serially in TOML order (numbering/merge/dedup semantics unchanged).
        ordered_contents = []
        for i, url in enumerate(urls):
            outcome = results[i]
            if isinstance(outcome, Exception):
                ctx.failed += 1
                if ctx.warning_callback:
                    ctx.warning_callback(url, outcome)
                    continue
                raise outcome
            content, filename = outcome
            if ctx.numeric_prefix:
                filename = f"{i + 1:0{width}d}_{filename}"
            unique_filename = generate_unique_filename(filename, existing_files_map[current_dir])
            file_path = os.path.join(current_dir, f"{unique_filename}.md")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            if ctx.merge_folders:
                ordered_contents.append(content)

        if ctx.merge_folders and ordered_contents:
            _write_merged_file(current_dir, ctx.output_root, ordered_contents)

    for key, value in data.items():
        if key == "urls" or not isinstance(value, dict):
            continue
        safe_key = clean_filename(key)
        new_dir = os.path.join(current_dir, safe_key)
        os.makedirs(new_dir, exist_ok=True)
        _process_category(value, new_dir, ctx, existing_files_map)


def convert_urls_from_toml(
    toml_file,
    output_dir,
    warning_callback=None,
    numeric_prefix=False,
    merge_folders=False,
    progress_callback=None,
):
    """Parses a TOML file and converts all URLs into output_dir.

    Returns {"total": <url count>, "failed": <failure count>}.
    """
    with open(toml_file, "rb") as f:
        data = tomllib.load(f)

    os.makedirs(output_dir, exist_ok=True)
    existing_files_map = {}
    with ThreadPoolExecutor(max_workers=BATCH_MAX_WORKERS) as executor:
        ctx = _BatchContext(
            output_dir,
            executor,
            warning_callback=warning_callback,
            numeric_prefix=numeric_prefix,
            merge_folders=merge_folders,
            progress_callback=progress_callback,
            total=_count_urls(data),
        )
        _process_category(data, output_dir, ctx, existing_files_map)
    return {"total": ctx.total, "failed": ctx.failed}
