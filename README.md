# AI-Powered Data Automation Agent

A Python CLI that turns natural-language requests into operations on local JSON datasets. A chat model generates synthetic records and selects LangChain tools. LangGraph runs each tool, returns the result to the model, and continues until the request is complete.

## Quick start

Use Python 3.11 or later.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
data-agent demo
```

On Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`. You can also invoke the CLI with `python -m data_automation_agent`.

The demo uses a scripted model and a temporary directory. It runs the real graph and storage tools, saves sample inventory, retrieves a filtered subset, and profiles the dataset. It requires no API key and makes no network calls.

## Web app

```bash
python -m pip install -e '.[dev]'
uvicorn app:app --reload
```

Open `http://localhost:8000` and choose **Run demo** for the preset workflow or **Live** to enter a prompt and supply an OpenAI API key. The web app sends the key with each live request and keeps it out of browser storage. Live requests send the prompt and any data read by the model to OpenAI.

The browser workspace holds up to eight datasets and can export them as JSON. Each browser keeps its own datasets. The web server uses temporary files for each run, and the CLI continues to use the local directory you specify.

Vercel can import this repository as a FastAPI project. The repository root contains the entry point and configuration, and the demo works without deployment environment variables.

## Run with an LLM

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, and optionally change `OPENAI_MODEL`. The default model is `gpt-4.1-mini`.

```bash
data-agent run --show-tools "Generate six fictional inventory items with sku, category and stock. Name the dataset inventory. Then report which fields are present."
data-agent run "Show the first three inventory records where category equals electronics."
data-agent run "Find inventory records where stock equals 0, save them as out-of-stock, and tell me how many you saved."
data-agent run "List my datasets."
```

Each command starts a fresh conversation and uses the same `./data/` directory by default. Use `data-agent run --data-dir ./my-datasets "List my datasets"` to select a different directory. With live mode, the request and tool results used to answer it are sent to OpenAI.

A command exits with status 1 if an operation reports an error. Use `--show-tools` to see which tools ran.

## Tools

| Tool | Behavior |
| --- | --- |
| `save_dataset` | Writes an array of 1–250 JSON objects to a new named file, up to 256 KiB. An existing name returns an error. |
| `list_datasets` | Lists saved dataset names with pagination. |
| `read_dataset` | Returns a page of records with an optional exact match on a top-level JSON field. |
| `profile_dataset` | Counts all records and reports field coverage. |

A dataset is one UTF-8 file, such as `data/inventory.json`. Names start with a lowercase letter or digit and may include underscores and hyphens. Writes publish each file atomically. A workflow can include multiple operations, and a successful write remains on disk if a later step fails.

## Development

```bash
python -m pip install -e '.[dev]'
ruff check .
ruff format --check .
pytest -q
```

The tests exercise the graph and storage without a live model credential.
