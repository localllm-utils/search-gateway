# Search Gateway

Search Gateway is an MCP server for web search and page extraction. It combines results from SearXNG, uses Crawl4AI when a page needs browser rendering, and runs ranking models locally. Docker Compose manages all six services.

[Read the documentation](https://localllm-utils.github.io/search-gateway/) for installation, MCP client setup, and an explanation of how local ranking and Wikipedia archives work.

## License

Commercial use requires prior written permission from the copyright holder. See [LICENSE](LICENSE) for the terms covering the project's own code and documentation. Third-party components, models, and datasets have their own licenses.

## Installation

You need a running Docker engine with Compose v2.20 or later, Python 3.9 or later, curl, and an internet connection. The stack supports Linux on AMD64 and ARM64. On macOS, use Docker Desktop or OrbStack.

Copy the repository to the machine where you want to run the gateway. From the repository root, run

```sh
./install
```

The installer downloads the models from public sources, generates local credentials, builds the gateway, starts the containers, and checks the MCP endpoint through Caddy.

The installer offers local Wikipedia archives in Russian, English, or both languages. Press Enter to skip the download and read articles online. To run without prompts, choose one of these commands.

| Command | Installation mode |
| --- | --- |
| `./install --yes` | Skip local Wikipedia |
| `./install --wiki ru` | Download Russian Wikipedia |
| `./install --wiki en` | Download English Wikipedia |
| `./install --wiki both` | Download both archives |
| `./install --yes --lan` | Allow network access and skip local Wikipedia |

Caddy listens on `127.0.0.1:4040` by default. The `--lan` flag exposes the port on all network interfaces. To use a different port, set `PORT` in the local `.env` file. If the installer lost its executable permission during copying, run `sh install`.

## Connect an MCP client

Replace `<API_KEY>` with the value of `API_KEY` from the local `.env` file. If your client runs on another machine, enable network access with `--lan` and replace `127.0.0.1` with the server hostname.

| URL | Purpose |
| --- | --- |
| `http://127.0.0.1:4040/<API_KEY>/gw/mcp` | Search Gateway with the `search` and `read_url` tools |
| `http://127.0.0.1:4040/<API_KEY>/mcp` | Standalone SearXNG MCP server |
| `http://127.0.0.1:4040/<API_KEY>/search?format=json&q=...` | Direct SearXNG search |

The `search` tool supports three modes.

- `fast` returns titles and snippets from the search engines.
- `highlights` fetches pages and selects passages relevant to the query using BM25, BGE, and E5.
- `full` returns the beginning of each page's extracted text.

Valkey stores SearXNG data in database 0 and the gateway cache in database 1.

## Check and manage the stack

- Run `./install --check` to verify the MCP tools and perform a live search with text extraction.
- Run `docker compose ps` to check container status.
- Run `docker compose down` to stop the services.

Running the installer again preserves existing credentials, checks file integrity with SHA-256, and resumes interrupted downloads.

## Update local Wikipedia

Run the installer again with the appropriate `--wiki` option. It selects the latest available `all_nopic` release for each language from the [Kiwix catalog](https://download.kiwix.org/zim/wikipedia/). These archives can take up tens of gigabytes. The installer shows their sizes and checks free disk space before downloading.

Older archives remain on disk. Use `./install --wiki none` to disable local Wikipedia.

## Models and local data

The `models.lock` file records download sources and SHA-256 checksums. A fresh installation uses prebuilt INT8 versions of [BGE](https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX) and [E5](https://huggingface.co/Xenova/multilingual-e5-small). The installer also recognizes earlier local model exports listed in `onnx.sha256`.

Git excludes `.env`, `onnx/`, and `zim_library/`. Only the tracked files are needed to install the stack on a new machine.
