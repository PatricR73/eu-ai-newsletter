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
| 4 | Relevance scoring | Done — chained into Ingest |
| 5 | Summarization (sidecar `/summarize` + n8n workflow) | Done — chained into Ingest |
| 6 | Ingest (RSS → dedup → relevance → summarize → save) | Verified end-to-end against live feeds; workflow left inactive |
| 7 | Ranking (`rank-issue.json`) | Verified end-to-end; workflow left inactive |
| 8–9 | HTML issue assembly + SMTP send (`assemble-issue.json`) | Verified end-to-end; live send untested (no real SMTP credential); workflow left inactive |

Work happens one slice at a time. Prefer a fresh conversation per slice rather than one long thread — see "Working in this repo" below.

## Architecture at a glance

- **Postgres 16 + pgvector** (`postgres_init/`) — `stories` (embeddings, HNSW index, plus `relevance_score`/`qualifies`/`summary`/`analysis`) and `dedup_log` tables.
- **Sidecar** (`sidecar/main.py`, FastAPI) — the only thing that talks to Anthropic. Exposes `/embed`, `/judge`, `/relevance`, `/summarize`, threshold GETs. n8n workflows call this instead of inlining prompts.
- **Prompt logic** lives in `scripts/llm_judge.py` (dedup judge), `scripts/relevance_scorer.py` (relevance), and `scripts/summarizer.py` (summary + analysis), imported by the sidecar.
- **n8n** (`n8n/workflows/*.json`) — orchestration graphs, edited via the n8n UI then exported to this repo. `dedup-engine.json`, `relevance-scorer.json`, and `summarizer.json` are standalone per-piece test harnesses (manual trigger, hardcoded test input). `ingest.json` is the real pipeline: hourly Schedule Trigger → 5 RSS feeds → skip already-known URLs → the same dedup/relevance/summarize logic, chained → save to `stories`. `rank-issue.json` runs weekly (Monday 06:00): picks the top 15 `qualifies = true AND issue_date IS NULL` stories by `relevance_score`, stamps them with today's date as `issue_date` so they won't be picked again. `assemble-issue.json` (workflow name "Assemble & Send Issue") runs weekly (Monday 06:15, right after ranking): selects the `stories` where `issue_date = (SELECT MAX(issue_date) ...)`, renders them into an email-safe HTML table layout (inline styles, 600px width, serious/low-frills tone for a compliance-officer audience) — the Code node returns both a plain `html` string field (used for the email body) and a binary version (used for the file write), so the send step doesn't need to read the file back or decode binary — writes to `/data/out/issues/issue-<date>.html` (host path `out/issues/`) via the `writeBinaryFile` node (binary data is built with `helpers.prepareBinaryData(buffer, filename, mimeType)`; inside a Code node the helpers object is the bare global `helpers`, not `this.helpers` or `$helpers`), then a `Should Send?` IF node gates on `$env.SEND_EMAIL === 'true' AND story_count > 0` before an `emailSend` node (`smtp` credential type — create one in n8n's Credentials UI pointing at `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD`; `fromEmail`/`toEmail` read `$env.SMTP_FROM`/`$env.SMTP_TO` directly). All pipeline workflows are currently inactive (toggle "Active" in the n8n UI to turn on real scheduling — `ingest.json` going active means real, recurring Anthropic spend). Note: the exported JSON files are not auto-synced into a running n8n instance — after editing a file, re-import it into the live workflow via the UI ("..." menu → Import from File, after clearing the canvas) rather than assuming the mounted `/data/workflows` folder keeps them in sync. Re-importing wipes node credentials — reattach via any one Postgres node (n8n propagates the credential to the others automatically) and Save before executing.
- **Config** (`config/*.json`) — thresholds read by the sidecar at runtime, not hardcoded.
- **Fixtures** (`fixtures/`) — labelled eval sets + last offline run logs, used by `scripts/test_*.py`.

Data flow: RSS feeds → skip known URLs → embed → dedup check (similarity bands, ambiguous band goes to LLM judge) → insert if distinct → relevance score → summarize if qualifying → weekly: rank top qualifying stories into an issue → render HTML issue → send via SMTP if enabled and there's something to send. This is the full pipeline — every slice in the original plan is built.

## Working in this repo

- Split work by component, one at a time: n8n workflow, sidecar, Postgres schema/migration, or scripts — don't mix in one session.
- `/clear` between unrelated tasks in the same session.
- n8n workflow JSON files are exports — edit via the n8n UI (`docker compose up`, import from `n8n/workflows/`) and re-export, don't hand-edit the JSON unless it's a small targeted fix.
- Sidecar tests run in Docker (`docker compose build sidecar && docker compose run --rm --no-deps sidecar pytest -q`) — this is also what CI (`.github/workflows/sidecar.yml`) does. Local pytest needs torch + model download, so prefer the Docker path.
- Offline harness scripts (`scripts/test_judge.py`, `scripts/test_relevance.py`) need the sidecar running (`docker compose up -d sidecar`) since they hit `/embed`.
- New Postgres volumes pick up schema changes from `postgres_init/`; existing volumes need a migration script under `scripts/` (see `scripts/migrate_stories_url_unique.sql` as the pattern) — schema changes are not retroactive to running volumes. Writing the migration script isn't enough on its own — actually run it (`docker compose exec -T postgres psql ... < scripts/migrate_....sql`) against the running volume, or it silently never applies. This bit us once: `stories.url` wasn't actually `UNIQUE` on the dev volume despite the migration being committed weeks earlier.
- Node `typeVersion`s in workflow JSON must match what's actually registered in the pinned n8n image (`docker-compose.yml`'s `n8n:1.123.69`). A version that doesn't exist fails silently client-side ("Cannot read properties of undefined (reading 'execute')") with no execution record — looks like a UI bug, isn't. If you bump the n8n image version, re-check node versions still resolve.
