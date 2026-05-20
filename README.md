# LLM Council (cursor-agent edition)

![llmcouncil](header.jpg)

> A fork of [karpathy/llm-council](https://github.com/karpathy/llm-council) that swaps the OpenRouter HTTP backend for the local `cursor-agent` CLI (no API key required) and adds a UI for managing the council members.

Instead of asking one LLM, you ask a **panel** of them and let them critique each other's answers. This repo is a small local web app where:

1. **Stage 1 — First opinions.** Your query goes to every council member in parallel. Their raw responses show up as tabs.
2. **Stage 2 — Peer review.** Each member sees the other responses (anonymized as `Response A / B / C` so it can't play favorites) and ranks them by accuracy and insight.
3. **Stage 3 — Final answer.** A designated **Chairman** model synthesizes everything into one coherent reply.

## What's different from upstream

| | upstream `karpathy/llm-council` | this fork |
|---|---|---|
| Model backend | OpenRouter HTTP API (needs API key + credits) | Local `cursor-agent -p` subprocess (uses your existing Cursor login) |
| Configuring members | Edit `backend/config.py` and restart | UI form, persisted to `data/discussants.json` |
| Per-member options | Just the model id | `name` / `role` / `model` / `description` (system prompt) / `mode` (ask/plan) / `timeout` / `enabled` / `env_vars` |
| Available models | Whatever OpenRouter routes you to | 100+ ids from `cursor-agent --list-models` (GPT-5.x, Claude 4.6/4.7, Composer 2/2.5, Codex 5.x, …) |
| Field design | n/a | Mirrors [slark](https://github.com/coppynight/slark)'s `Agent` schema |

## Screenshots

### Main view

The home screen with the new **⚙ Discussants** entry point at the bottom of the sidebar:

![welcome](docs/screenshots/01-welcome.png)

### A council run, end to end

Stage 1 (individual tabs) → Stage 2 (peer review with **de-anonymized** model names shown in bold for readability):

![stage1+stage2](docs/screenshots/05-stage1.png)

Each reviewer's full evaluation + the parsed `FINAL RANKING:`:

![stage2 review](docs/screenshots/06-stage2-review.png)

Aggregate rankings (avg position across all peer evaluations) + the Chairman's final synthesis:

![aggregate + stage3](docs/screenshots/06-aggregate-and-stage3.png)

While the run is in flight you see per-stage progress:

![running](docs/screenshots/04-stage-loading.png)

### Configuring the council (new in this fork)

Click **⚙ Discussants** in the sidebar to manage who participates. Three tabs (Council / Chairman / Title) with per-row enabled toggle, Edit, Delete:

![council tab](docs/screenshots/02-discussants-council.png)

![chairman tab](docs/screenshots/02b-discussants-chairman.png)

The Create/Edit form pulls the model dropdown from `cursor-agent --list-models`. `description` is injected as a system prompt; `mode=ask` keeps each discussant in read-only Q&A and stops it from poking at your filesystem. Advanced expands to per-discussant env vars:

![form](docs/screenshots/03-discussant-form.png)

## Setup

### 1. Prerequisites

- Python ≥ 3.10 with [uv](https://docs.astral.sh/uv/)
- Node.js ≥ 20 with npm
- **Cursor CLI** installed and logged in:

  ```bash
  which cursor-agent          # should resolve
  cursor-agent --version      # any recent version
  cursor-agent login          # if not already
  cursor-agent --list-models  # sanity-check that you can list models
  ```

  No `OPENROUTER_API_KEY` needed. Inference cost is whatever your Cursor plan charges.

### 2. Install

```bash
uv sync                 # backend
cd frontend && npm install && cd ..   # frontend
```

### 3. Run

Option A — one-shot:
```bash
./start.sh
```

Option B — manual, two terminals:
```bash
# terminal 1
uv run python -m backend.main          # FastAPI on :8001

# terminal 2
cd frontend && npm run dev             # Vite on :5173
```

Open http://localhost:5173.

On first launch the backend seeds `data/discussants.json` with a 3-vendor council (GPT-5.5 + Claude Sonnet 4.6 + Composer 2.5), a Chairman, and a Title generator. Tweak from the UI; changes hit disk immediately.

## How it works

```
your prompt
   │
   ▼  asyncio.gather across enabled "council" discussants
Stage 1 ── cursor-agent -p --mode ask --model <m> <prompt>   (parallel)
   │
   ▼  anonymize as Response A / B / C, build review prompt
Stage 2 ── parallel review + "FINAL RANKING:" parsing
   │
   ▼  aggregate (avg rank position across reviewers)
   │
Stage 3 ── chairman discussant synthesizes from stage 1 + 2
   │
   ▼
final answer + per-stage transcripts + rankings (returned via SSE)
```

Each `cursor-agent` invocation runs in an empty sandbox workspace (`/tmp/llm-council-sandbox`) with `--mode ask`, so the agent has no source tree to read and no shell to run — it degrades cleanly to a pure text Q&A LLM.

## Tech stack

- **Backend:** FastAPI · async subprocess driver around `cursor-agent` (no HTTP client to anything external) · JSON storage
- **Frontend:** React 19 + Vite · `react-markdown`
- **Inference:** local `cursor-agent` CLI (stream-json output parsing inspired by [slark](https://github.com/coppynight/slark)'s `cursor-adapter`)
- **Storage:** `data/conversations/` for chats, `data/discussants.json` for the council config — both git-ignored by default

## Layout

```
backend/
├── main.py              # FastAPI app + /api/discussants CRUD + /api/models
├── cursor_agent.py      # cursor-agent subprocess driver + stream-json parser
├── council.py           # 3-stage orchestration; reads discussants from the store
├── discussants.py       # JSON store + seed defaults for the 3 roles
├── storage.py           # conversation persistence
└── config.py            # constants (DATA_DIR)

frontend/src/components/
├── ChatInterface.jsx + Stage1/2/3.jsx   # chat view
├── Sidebar.jsx                          # conversations list + ⚙ Discussants entry
└── DiscussantsModal.jsx                 # the new config UI
```

## Vibe code alert (from upstream, still applies)

This started as karpathy's Saturday hack and this fork is in the same spirit — built fast, not lovingly engineered. It's provided as inspiration; bend it to your own needs rather than wait for support.

## License

MIT (inherited from upstream).
