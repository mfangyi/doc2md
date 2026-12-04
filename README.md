# 📝 Doc2MD

Doc2MD is a simple yet powerful Streamlit-based web application that allows you to convert various documents and web pages into clean Markdown format. It leverages **Microsoft's MarkItDown** library for high-quality conversion.

**🌐 Try it online:** [doc2md.streamlit.app](https://doc2md.streamlit.app/)

## ✨ Features

- **Upload Files**: Convert local documents (PDF, Docx, etc.) to Markdown instantly.
- **Paste URLs**: Fetch and convert web content to Markdown by simply pasting a link.
- **Batch Conversion**: Upload a TOML file containing multiple URLs to convert them in bulk and download the results as a structured ZIP file.
- **Extract Links**: Pull all hyperlinks from a webpage, export them as TOML, or send them straight to Batch Conversion in one click.
- **Easy Download**: Download your converted Markdown files with a single click.

## Supported formats

Powered by MarkItDown with all optional converters installed: PDF, Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), HTML, CSV/JSON/XML, plain text, images (text extraction), EPub, ZIP archives, and more.

## Limits & security

The app is designed to be safe to expose publicly:

- Only `http://` and `https://` URLs are fetched; `file:` and other schemes are rejected.
- Requests to localhost, private/link-local/reserved IP ranges (including DNS-resolved addresses) are blocked, and every redirect hop is re-validated (max 5 hops).
- Timeouts: 10s connect / 30s read. Maximum download size: 20 MB per URL; maximum upload size: 50 MB.
- Batch conversion fetches 4 URLs in parallel while preserving TOML order in filenames, numbering, and merged files.
- TOML category keys are sanitized into safe folder names (no path traversal).

## How to run it on your own machine

Prerequisite: install `uv` if you don't already have it.

```
$ curl -LsSf https://astral.sh/uv/install.sh | sh
```

1. Sync the dependencies

   ```
   $ uv sync
   ```

2. Run the app

   ```
   $ uv run streamlit run streamlit_app.py
   ```

### Development

```
$ uv sync                  # installs dev tools (pytest, ruff) too
$ uv run ruff check .      # lint
$ uv run ruff format .     # format
$ uv run pytest            # run the offline test suite
```

## Batch Conversion (TOML)

To use the batch conversion feature, upload a TOML file with the following format:

```toml
[news.tech]
urls = [
    "https://example.com/tech1",
    "https://example.com/tech2"
]

[news.sports]
urls = [
    "https://example.com/sports1"
]
```

A root-level `urls = [...]` list (without any category table) is also supported; its files land at the top level of the ZIP.

### Automatic Directory Creation
Unquoted dotted table keys create nested folders: a table named `[news.tech]` results in a folder structure like `news/tech/` inside the final ZIP file. A quoted key such as `["news.tech"]` is a single category name and becomes one folder literally named `news.tech`. This helps in keeping your converted files organized.

## License

This project is licensed under the Apache License 2.0. See the [LICENSE](LICENSE) file for details.

This project includes software from the **markitdown** project, which is licensed under the MIT License.

## Acknowledgments

- [Microsoft MarkItDown](https://github.com/microsoft/markitdown) for the powerful conversion engine.
- [Streamlit](https://streamlit.io/) for the amazing web framework.
