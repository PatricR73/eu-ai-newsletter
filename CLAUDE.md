# EU AI Newsletter

Weekly pipeline for an EU AI Act / national-implementation newsletter: embed candidates, score relevance, deduplicate same-event coverage, then (later) assemble and optionally email an issue.

Full setup/quick-start/API reference lives in `README.md` — don't duplicate it here, read it when you need those details.

## Build status (slices)

| Slice | Piece | State |
|-------|--------|--------|
| 0 | Docker Compose stack | Done |
| 1 | Embedding sidecar (`bge-small-en-v1.5`) | Done |
| 2 | Labelled pairs + dedup thresholds | Done |
| 3 | Dedup engine (Postgres + LLM judge) | Done |
| 4 | Relevance scoring | Offline + n8n wired to sidecar; not yet chained to ingest |
| 5 | Summarization (sidecar `/summarize` + n8n workflow) | Wired and verified end-to-end via n8n; blocked on a valid `ANTHROPIC_API_KEY` |
| 6–9 | Ingest, ranking, HTML issue, SMTP | Not started |

Work happens one slice at a time. Prefer a fresh conversation per slice rather than one long thread — see "Working in this repo" below.

## Architecture at a glance

- **Postgres 16 + pgvector** (`postgres_init/`) — `stories` (embeddings, HNSW index) and `dedup_log` tables.
- **Sidecar** (`sidecar/main.py`, FastAPI) — the only thing that talks to Anthropic. Exposes `/embed`, `/judge`, `/relevance`, `/summarize`, threshold GETs. n8n workflows call this instead of inlining prompts.
- **Prompt logic** lives in `scripts/llm_judge.py` (dedup judge), `scripts/relevance_scorer.py` (relevance), and `scripts/summarizer.py` (summary + analysis), imported by the sidecar.
- **n8n** (`n8n/workflows/*.json`) — orchestration graphs, edited via the n8n UI then exported to this repo. `dedup-engine.json`, `relevance-scorer.json`, and `summarizer.json` are the current ones. Note: the exported JSON files are not auto-synced into a running n8n instance — after editing a file, re-import it into the live workflow via the UI ("..." menu → Import from File, after clearing the canvas) rather than assuming the mounted `/data/workflows` folder keeps them in sync.
- **Config** (`config/*.json`) — thresholds read by the sidecar at runtime, not hardcoded.
- **Fixtures** (`fixtures/`) — labelled eval sets + last offline run logs, used by `scripts/test_*.py`.

Data flow: candidate story → embed → dedup check (similarity bands, ambiguous band goes to LLM judge) → relevance score → (future) rank/assemble/send.

## Working in this repo

- Split work by component, one at a time: n8n workflow, sidecar, Postgres schema/migration, or scripts — don't mix in one session.
- `/clear` between unrelated tasks in the same session.
- n8n workflow JSON files are exports — edit via the n8n UI (`docker compose up`, import from `n8n/workflows/`) and re-export, don't hand-edit the JSON unless it's a small targeted fix.
- Sidecar tests run in Docker (`docker compose build sidecar && docker compose run --rm --no-deps sidecar pytest -q`) — this is also what CI (`.github/workflows/sidecar.yml`) does. Local pytest needs torch + model download, so prefer the Docker path.
- Offline harness scripts (`scripts/test_judge.py`, `scripts/test_relevance.py`) need the sidecar running (`docker compose up -d sidecar`) since they hit `/embed`.
- New Postgres volumes pick up schema changes from `postgres_init/`; existing volumes need a migration script under `scripts/` (see `scripts/migrate_stories_url_unique.sql` as the pattern) — schema changes are not retroactive to running volumes.
- Node `typeVersion`s in workflow JSON must match what's actually registered in the pinned n8n image (`docker-compose.yml`'s `n8n:1.123.69`). A version that doesn't exist fails silently client-side ("Cannot read properties of undefined (reading 'execute')") with no execution record — looks like a UI bug, isn't. If you bump the n8n image version, re-check node versions still resolve.
