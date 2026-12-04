import io
import os
import tempfile
import tomllib
import zipfile

import requests
import streamlit as st

from src.converter import convert_stream, convert_url, convert_urls_from_toml, count_urls
from src.extractor import extract_links, format_toml
from src.http import FetchError
from src.utils import clean_filename

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB

TOML_TEMPLATE = """[news.tech]
urls = [
    "https://example.com/tech-article-1",
    "https://example.com/tech-article-2",
]

[news.sports]
urls = [
    "https://example.com/sports-article-1",
]
"""

NAV_LABELS = {
    "file": "📄 File",
    "url": "🔗 Single URL",
    "batch": "📦 Batch URLs",
}

BATCH_MODE_LABELS = {
    "extract": "🌐 Extract from webpage",
    "upload": "📁 Upload TOML file",
}


def _friendly_error(e):
    """Maps raw exceptions to short, user-facing messages."""
    if isinstance(e, FetchError):
        return str(e)
    if isinstance(e, requests.exceptions.Timeout):
        return "The site took too long to respond. Please try again later."
    if isinstance(e, requests.exceptions.ConnectionError):
        return "Could not connect to the site. Check the URL or try again later."
    if isinstance(e, requests.exceptions.HTTPError):
        return f"The site returned an error response: {e}"
    return str(e)


def _fresh_result(key, source):
    """Returns a stored result only while it matches the input that produced it.

    Results carry a fingerprint of their input (file id, URL text, options);
    changing the input automatically hides the stale result.
    """
    result = st.session_state.get(key)
    if result is not None and source is not None and result.get("source") == source:
        return result
    return None


# Streamlit App Configuration
st.set_page_config(page_title="Doc2MD", page_icon="📝", layout="centered")
st.title("📝 Doc2MD")
st.write("Convert various documents and URLs to Markdown using **Microsoft's MarkItDown** library.")

# Flat, single-level navigation.
nav = st.segmented_control(
    "Function",
    options=list(NAV_LABELS),
    format_func=NAV_LABELS.get,
    key="nav",
    default="file",
    label_visibility="collapsed",
    width="stretch",
)

if nav is None:
    st.info("👆 Choose a function above to get started.")

if nav == "file":
    st.markdown("### 📄 Upload a Document")
    uploaded_file = st.file_uploader("Choose a file to convert")
    file_too_large = uploaded_file is not None and uploaded_file.size > MAX_UPLOAD_BYTES
    if file_too_large:
        st.warning(f"File too large (limit {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
    if st.button("Convert File", type="primary", disabled=uploaded_file is None or file_too_large):
        with st.spinner("Converting..."):
            try:
                content, _ = convert_stream(uploaded_file, uploaded_file.name)
                st.session_state.file_result = {
                    "source": uploaded_file.file_id,
                    "content": content,
                    "filename": f"{os.path.splitext(uploaded_file.name)[0]}.md",
                }
                st.session_state.file_md_text = content
            except Exception as e:
                st.session_state.pop("file_result", None)
                st.error(f"Error converting file: {_friendly_error(e)}")

    result = _fresh_result("file_result", uploaded_file.file_id if uploaded_file else None)
    if result:
        st.success(f"Conversion successful: {result['filename']}")
        st.markdown("### Markdown Output:")
        if "file_md_text" not in st.session_state:
            st.session_state.file_md_text = result["content"]
        st.text_area("markdown", key="file_md_text", height=400, label_visibility="collapsed")
        st.download_button(
            label="Download Markdown",
            data=st.session_state.get("file_md_text", result["content"]).encode("utf-8"),
            file_name=result["filename"],
            mime="text/markdown",
        )

if nav == "url":
    st.markdown("### 🔗 Paste a Single URL")
    url_input = st.text_input(
        "Enter URL", placeholder="https://example.com/article", label_visibility="collapsed"
    )
    url_clean = url_input.strip()
    if st.button("Convert URL", type="primary", disabled=not url_clean):
        with st.spinner("Converting..."):
            try:
                content, filename = convert_url(url_clean)
                st.session_state.url_result = {
                    "source": url_clean,
                    "content": content,
                    "filename": f"{filename}.md",
                }
                st.session_state.url_md_text = content
            except Exception as e:
                st.session_state.pop("url_result", None)
                st.error(f"Error converting URL: {_friendly_error(e)}")

    result = _fresh_result("url_result", url_clean or None)
    if result:
        st.success(f"Conversion successful: {result['filename']}")
        st.markdown("### Markdown Output:")
        if "url_md_text" not in st.session_state:
            st.session_state.url_md_text = result["content"]
        st.text_area("markdown-url", key="url_md_text", height=400, label_visibility="collapsed")
        st.download_button(
            label="Download Markdown",
            data=st.session_state.get("url_md_text", result["content"]).encode("utf-8"),
            file_name=result["filename"],
            mime="text/markdown",
        )

if nav == "batch":
    st.markdown("### 📦 Batch Convert URLs")
    st.write(
        "Convert a list of URLs into a structured ZIP of Markdown files. "
        "Get your list by extracting links from a webpage or uploading a TOML file."
    )

    # ---- Step 1: get the URL list (extract or upload) ----
    st.markdown("**Step 1 · Get your URL list**")
    batch_mode = st.pills(
        "URL list source",
        options=list(BATCH_MODE_LABELS),
        format_func=BATCH_MODE_LABELS.get,
        key="batch_mode",
        default="extract",
        label_visibility="collapsed",
    )

    toml_bytes = None
    toml_source = None
    source_desc = None
    url_count = 0

    if batch_mode == "extract":
        extract_url_input = st.text_input(
            "Website URL",
            placeholder="e.g., https://news.ycombinator.com",
            label_visibility="collapsed",
        )
        dedup_sort = st.checkbox(
            "Deduplicate and sort",
            value=True,
            help=(
                "Deduplicate links and sort them alphabetically. If unchecked, preserves "
                "order of appearance (consecutive duplicates removed)."
            ),
        )
        extract_clean = extract_url_input.strip()
        extract_source = (extract_clean, dedup_sort) if extract_clean else None
        if st.button("Extract Links", type="primary", disabled=not extract_clean):
            with st.spinner("Fetching and analyzing page content..."):
                try:
                    title, links = extract_links(extract_clean, deduplicate_and_sort=dedup_sort)
                    st.session_state.extract_result = {
                        "source": extract_source,
                        "title": title,
                        "links": links,
                        "toml": format_toml(title, links),
                    }
                except Exception as e:
                    st.session_state.pop("extract_result", None)
                    st.error(f"Error extracting links: {_friendly_error(e)}")

        extracted = _fresh_result("extract_result", extract_source)
        if extracted:
            if not extracted["links"]:
                st.info("No hyperlinks found on this page.")
            else:
                st.success(
                    f"Extracted {len(extracted['links'])} links from '{extracted['title']}'."
                )
                with st.expander(f"Review links & TOML ({len(extracted['links'])})"):
                    st.dataframe(
                        {"Link": extracted["links"]},
                        column_config={"Link": st.column_config.LinkColumn("Link", width="large")},
                        hide_index=True,
                        height=320,
                        width="stretch",
                    )
                    st.code(extracted["toml"], language="toml")
                    st.download_button(
                        label="📥 Download TOML",
                        data=extracted["toml"],
                        file_name=f"{clean_filename(extracted['title'])}.toml",
                        mime="text/toml",
                    )
                # A successful extraction feeds the pipeline directly.
                toml_bytes = extracted["toml"].encode("utf-8")
                toml_source = ("extract", extract_source)
                source_desc = f"webpage extraction ('{extracted['title']}')"
                url_count = len(extracted["links"])

    elif batch_mode == "upload":
        st.download_button(
            label="📥 Download TOML Template",
            data=TOML_TEMPLATE.encode("utf-8"),
            file_name="template.toml",
            mime="text/plain",
        )
        uploaded_toml = st.file_uploader("Upload a TOML file", type="toml")
        if uploaded_toml is not None:
            raw = uploaded_toml.getvalue()
            try:
                parsed = tomllib.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
                st.error(f"Invalid TOML file: {e}")
            else:
                toml_bytes = raw
                toml_source = ("file", uploaded_toml.file_id)
                source_desc = f"uploaded file ({uploaded_toml.name})"
                url_count = count_urls(parsed)

    if toml_bytes is not None:
        if url_count == 0:
            st.info("The URL list is empty — nothing to convert.")
        else:
            st.success(f"✅ Ready: {url_count} URLs from {source_desc}")

    # ---- Step 2: output options ----
    st.divider()
    st.markdown("**Step 2 · Output options**")
    col_opt1, col_opt2 = st.columns(2)
    with col_opt1:
        use_numeric_prefix = st.checkbox(
            "Add numeric prefix to filenames",
            value=False,
            help=(
                "Adds a zero-padded index before each filename (e.g. 01_title.md, "
                "02_title.md) to reflect the original URL order in the TOML."
            ),
        )
    with col_opt2:
        merge_folders = st.checkbox(
            "Merge folder into single file",
            value=False,
            help=(
                "For each category folder, concatenates all its pages in TOML order "
                "into a single {folder}.md, saved next to the folder."
            ),
        )

    # ---- Step 3: convert ----
    st.divider()
    st.markdown("**Step 3 · Convert**")
    batch_source = (toml_source, use_numeric_prefix, merge_folders) if toml_source else None
    can_convert = toml_bytes is not None and url_count > 0
    convert_label = f"Convert {url_count} URLs" if can_convert else "Convert"
    if st.button(convert_label, type="primary", disabled=not can_convert):
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                toml_path = os.path.join(tmp_dir, "uploaded.toml")
                with open(toml_path, "wb") as f:
                    f.write(toml_bytes)

                output_dir = os.path.join(tmp_dir, "raw")
                warnings = []
                progress_bar = st.progress(0.0, text="Converting URLs...")

                def on_progress(done, total):
                    fraction = done / total if total else 1.0
                    progress_bar.progress(fraction, text=f"Converted {done}/{total} URLs...")

                def on_warning(url, e):
                    warnings.append((url, _friendly_error(e)))

                stats = convert_urls_from_toml(
                    toml_path,
                    output_dir,
                    warning_callback=on_warning,
                    numeric_prefix=use_numeric_prefix,
                    merge_folders=merge_folders,
                    progress_callback=on_progress,
                )

                if stats["total"] == 0:
                    progress_bar.empty()
                    st.session_state.pop("batch_result", None)
                    st.info("No URLs found in the TOML file.")
                else:
                    zip_buffer = io.BytesIO()
                    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
                        for root, _, files in os.walk(output_dir):
                            for file in files:
                                file_path = os.path.join(root, file)
                                arcname = os.path.relpath(file_path, output_dir)
                                zipf.write(file_path, arcname)
                    progress_bar.empty()
                    st.session_state.batch_result = {
                        "source": batch_source,
                        "zip": zip_buffer.getvalue(),
                        "total": stats["total"],
                        "failed": stats["failed"],
                        "warnings": warnings,
                    }
        except Exception as e:
            st.session_state.pop("batch_result", None)
            st.error(f"Error during batch conversion: {_friendly_error(e)}")

    result = _fresh_result("batch_result", batch_source)
    if result:
        converted = result["total"] - result["failed"]
        if result["failed"]:
            st.warning(f"Converted {converted}/{result['total']} URLs ({result['failed']} failed).")
            with st.expander(f"⚠️ Failure details ({result['failed']})"):
                for url, err in result["warnings"]:
                    st.markdown(f"- `{url}`: {err}")
        else:
            st.success(f"Converted all {converted} URLs successfully!")
        st.download_button(
            label="Download All as ZIP",
            data=result["zip"],
            file_name="raw.zip",
            mime="application/zip",
        )
