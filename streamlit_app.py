import io
import os
import tempfile
import zipfile

import streamlit as st

from src.converter import convert_stream, convert_url, convert_urls_from_toml
from src.extractor import extract_links, format_toml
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

# Streamlit App Configuration
st.set_page_config(page_title="Doc2MD", page_icon="📝", layout="centered")
st.title("📝 Doc2MD")
st.write("Convert various documents and URLs to Markdown using **Microsoft's MarkItDown** library.")

# Streamlit Tabs
tab1, tab2 = st.tabs(["📄 Upload File", "🌐 Convert URL(s)"])

with tab1:
    st.markdown("### 📄 Upload a Document")
    uploaded_file = st.file_uploader("Choose a file to convert")
    if uploaded_file and st.button("Convert File", type="primary"):
        if uploaded_file.size > MAX_UPLOAD_BYTES:
            st.error(f"File too large (limit {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
        else:
            with st.spinner("Converting..."):
                try:
                    content, _ = convert_stream(uploaded_file, uploaded_file.name)
                    st.session_state.file_result = {
                        "content": content,
                        "filename": f"{os.path.splitext(uploaded_file.name)[0]}.md",
                    }
                    st.session_state.file_md_text = content
                    st.success("Conversion successful!")
                except Exception as e:
                    st.session_state.pop("file_result", None)
                    st.error(f"Error converting file: {e}")

    if "file_result" in st.session_state:
        result = st.session_state.file_result
        st.markdown("### Markdown Output:")
        st.text_area("markdown", key="file_md_text", height=400, label_visibility="collapsed")
        st.download_button(
            label="Download Markdown",
            data=st.session_state.get("file_md_text", result["content"]).encode("utf-8"),
            file_name=result["filename"],
            mime="text/markdown",
        )

with tab2:
    st.markdown("### 🌐 URL Conversion & Tools")
    st.write(
        "Convert single pages, batch-convert from TOML, or extract page links "
        "to generate TOML configurations."
    )

    sub_tab1, sub_tab2, sub_tab3 = st.tabs(
        ["🔗 Single URL", "📦 Batch Convert (TOML)", "🔍 Extract Links to TOML"]
    )

    with sub_tab1:
        st.markdown("#### Paste a Single URL")
        url_input = st.text_input(
            "Enter URL", placeholder="https://example.com/article", label_visibility="collapsed"
        )
        if url_input and st.button("Convert URL", type="primary"):
            with st.spinner("Converting..."):
                try:
                    content, filename = convert_url(url_input)
                    st.session_state.url_result = {
                        "content": content,
                        "filename": f"{filename}.md",
                    }
                    st.session_state.url_md_text = content
                    st.success("Conversion successful!")
                except Exception as e:
                    st.session_state.pop("url_result", None)
                    st.error(f"Error converting URL: {e}")

        if "url_result" in st.session_state:
            result = st.session_state.url_result
            st.markdown("### Markdown Output:")
            st.text_area(
                "markdown-url", key="url_md_text", height=400, label_visibility="collapsed"
            )
            st.download_button(
                label="Download Markdown",
                data=st.session_state.get("url_md_text", result["content"]).encode("utf-8"),
                file_name=result["filename"],
                mime="text/markdown",
            )

    with sub_tab2:
        st.markdown("#### Batch Convert from TOML")
        st.write(
            "Upload a TOML file containing lists of URLs organized by categories. "
            "You will receive a structured ZIP file."
        )

        st.download_button(
            label="📥 Download TOML Template",
            data=TOML_TEMPLATE.encode("utf-8"),
            file_name="template.toml",
            mime="text/plain",
        )

        st.markdown(" ")
        uploaded_toml = st.file_uploader("Upload a TOML file", type="toml")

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

        if uploaded_toml and st.button("Convert TOML", type="primary"):
            try:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    toml_path = os.path.join(tmp_dir, "uploaded.toml")
                    with open(toml_path, "wb") as f:
                        f.write(uploaded_toml.getvalue())

                    output_dir = os.path.join(tmp_dir, "raw")
                    warnings = []
                    progress_bar = st.progress(0.0, text="Converting URLs...")

                    def on_progress(done, total):
                        fraction = done / total if total else 1.0
                        progress_bar.progress(fraction, text=f"Converted {done}/{total} URLs...")

                    def on_warning(url, e):
                        warnings.append((url, str(e)))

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
                            "zip": zip_buffer.getvalue(),
                            "total": stats["total"],
                            "failed": stats["failed"],
                            "warnings": warnings,
                        }
            except Exception as e:
                st.session_state.pop("batch_result", None)
                st.error(f"Error during batch conversion: {e}")

        if "batch_result" in st.session_state:
            result = st.session_state.batch_result
            converted = result["total"] - result["failed"]
            if result["failed"]:
                st.warning(
                    f"Converted {converted}/{result['total']} URLs ({result['failed']} failed)."
                )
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

    with sub_tab3:
        st.markdown("#### Extract Links from Webpage")
        st.write("Enter a website URL to extract all hyperlinks and export them in TOML format.")

        extract_url_input = st.text_input(
            "Website URL", placeholder="e.g., https://www.google.com", label_visibility="collapsed"
        )
        dedup_sort = st.checkbox(
            "Deduplicate and sort",
            value=True,
            help=(
                "Deduplicate links and sort them alphabetically. If unchecked, preserves "
                "order of appearance (consecutive duplicates removed)."
            ),
        )

        if st.button("Extract Hyperlinks", type="primary"):
            if not extract_url_input:
                st.warning("Please enter a valid URL.")
            else:
                with st.spinner("Fetching and analyzing page content..."):
                    try:
                        title, links = extract_links(
                            extract_url_input, deduplicate_and_sort=dedup_sort
                        )
                        st.session_state.extract_result = {
                            "title": title,
                            "links": links,
                            "toml": format_toml(title, links),
                        }
                    except Exception as e:
                        st.session_state.pop("extract_result", None)
                        st.error(f"Error extracting links: {e}")

        if "extract_result" in st.session_state:
            result = st.session_state.extract_result
            title, links = result["title"], result["links"]
            if not links:
                st.info("No hyperlinks found on this page.")
            else:
                st.success(f"Successfully extracted {len(links)} links from '{title}'.")
                st.divider()
                col1, col2 = st.columns([2, 1])
                with col1:
                    st.write(f"**Page Title:** {title}")
                    st.write(f"**Total Links:** {len(links)}")
                with col2:
                    st.download_button(
                        label="📥 Download TOML",
                        data=result["toml"],
                        file_name=f"{clean_filename(title)}.toml",
                        mime="text/toml",
                        width="stretch",
                    )
                with st.expander("Preview TOML Content"):
                    st.code(result["toml"], language="toml")
                st.markdown("### Extracted Links")
                for link in links:
                    st.markdown(f"- {link}")
