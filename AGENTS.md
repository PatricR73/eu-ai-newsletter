# EU AI Newsletter

Weekly pipeline for an EU AI Act / national-implementation newsletter: candidates
are embedded, scored for relevance, deduplicated against same-event coverage,
summarized, then assembled into a weekly HTML issue and optionally emailed.

Setup, quick start, and the sidecar API reference are in `README.md`.

## Architecture

- **Postgres 16 + pgvector** (`postgres_init/`) — `stories` (embeddings, HNSW index,
  `relevance_score`/`qualifies`/`summary`/`analysis`) and `dedup_log`.
- **Sidecar** (`sidecar/main.py`, FastAPI) — the only process that talks to Anthropic.
  Exposes `/embed`, `/judge`, `/relevance`, `/summarize`, and the threshold GETs.
  n8n workflows call these endpoints instead of inlining prompts.
- **Prompt logic** lives in `scripts/llm_judge.py` (dedup judge),
  `scripts/relevance_scorer.py` (relevance), `scripts/summarizer.py` (summary +
  analysis), imported by the sidecar.
- **n8n** (`n8n/workflows/*.json`) — orchestration graphs, edited in the n8n UI and
  exported to this repo. `dedup-engine.json`, `relevance-scorer.json`, and
  `summarizer.json` are standalone per-piece test harnesses (manual trigger,
  hardcoded test input). `ingest.json` is the real pipeline: hourly Schedule Trigger
  → 5 RSS feeds → skip already-known URLs → dedup → relevance → summarize → save.
  `rank-issue.json` runs weekly (Monday 06:00): picks the top 15
  `qualifies = true AND issue_date IS NULL` stories by `relevance_score`, stamps
  them with today's date as `issue_date`. `assemble-issue.json` runs weekly
  (Monday 06:15): selects `issue_date = (SELECT MAX(issue_date) ...)`, renders
  email-safe HTML (inline styles, 600px width, low-frills tone for a
  compliance-officer audience), writes `out/issues/issue-<date>.html` via
  `writeBinaryFile`, then a `Should Send?` IF node gates on
  `$env.SEND_EMAIL === 'true' AND story_count > 0` before the `emailSend` node
  (`smtp` credential pointing at `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` in the
  n8n Credentials UI; `fromEmail`/`toEmail` read `$env.SMTP_FROM`/`$env.SMTP_TO`).
  All pipeline workflows are currently inactive — flip "Active" in the UI to turn
  on scheduling (doing so on `ingest.json` means real, recurring Anthropic spend).
- **Config** (`config/*.json`) — thresholds read by the sidecar at runtime.
- **Fixtures** (`fixtures/`) — labelled eval sets + last offline run logs, used by
  `scripts/test_*.py`.

Data flow: RSS feeds → skip known URLs → embed → dedup (similarity bands; the
ambiguous band goes to the LLM judge) → insert if distinct → relevance score →
summarize if qualifying → weekly: rank top qualifying stories into an issue →
render HTML issue → send via SMTP if enabled and there's something to send.

## Gotchas

- n8n workflow JSONs are exports. Edit in the n8n UI, re-export, and only
  hand-edit for small targeted fixes. The mounted `/data/workflows` folder does
  not auto-sync into a running n8n instance — after editing a file, re-import it
  via the UI. Importing wipes node credentials: reattach via any one Postgres node
  (n8n propagates the credential to the others) and Save before executing.
- Node `typeVersion`s must match what's registered in the pinned n8n image
  (`n8n:1.123.69` in `docker-compose.yml`). A version that doesn't exist fails
  silently client-side ("Cannot read properties of undefined (reading 'execute')")
  with no execution record — looks like a UI bug, isn't. Re-check if you bump the
  image.
- Schema changes in `postgres_init/` apply only to fresh volumes. Existing volumes
  need a migration script under `scripts/` (see `scripts/migrate_stories_url_unique.sql`)
  and it must actually be run (`docker compose exec -T postgres psql ... < scripts/migrate_....sql`)
  — writing the script alone never applies it. This bit us once: `stories.url`
  wasn't `UNIQUE` on the dev volume for weeks after the migration was committed.
- Sidecar tests run in Docker (`docker compose build sidecar && docker compose run
  --rm --no-deps sidecar pytest -q`), which is also what CI
  (`.github/workflows/sidecar.yml`) does. Local pytest needs torch + model
  download; prefer the Docker path.
- Offline harness scripts (`scripts/test_judge.py`, `scripts/test_relevance.py`)
  need the sidecar up (`docker compose up -d sidecar`) since they hit `/embed`.
