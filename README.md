# EU AI Newsletter

An automated pipeline that watches EU AI Act news and national-implementation
coverage, filters it down to what's actually relevant (not just anything mentioning
"AI" and "EU"), deduplicates the inevitable five outlets covering the same event, and
summarizes each qualifying story — for compliance officers and legal/policy teams at
companies who need to track this space but don't have time to read every outlet
themselves. The pipeline is built end-to-end (RSS → dedup → relevance → summarize →
weekly ranked issue → optional email); see Status below for what's running versus
what still needs a human to flip on.

## Status

![n8n workflow list](https://github.com/user-attachments/assets/9cc35c8c-bfcf-4d27-b5a9-3c435642a268)

| Slice | Piece | State |
|-------|--------|--------|
| 0 | Docker Compose stack | Done |
| 1 | Embedding sidecar (`bge-small-en-v1.5`) | Done |
| 2 | Labelled pairs + dedup thresholds | Done |
| 3 | Dedup engine (Postgres + LLM judge) | Done — judge now via sidecar |
| 4 | Relevance scoring | Done — chained into Ingest |
| 5 | Summarization (sidecar `/summarize` + n8n workflow) | Done — chained into Ingest |
| 6 | Ingest (RSS → dedup → relevance → summarize → save) | Verified end-to-end against live feeds; workflow left inactive (manual/schedule trigger present but not turned on) |
| 7 | Ranking (`rank-issue.json` — top qualifying stories, weekly) | Verified end-to-end; workflow left inactive |
| 8–9 | HTML issue assembly + SMTP send (`assemble-issue.json`) | Verified end-to-end (both the send-gate-closed and send-gate-open paths); renders email-safe HTML to `out/issues/`; sending requires a real SMTP credential (none configured) and `SEND_EMAIL=true`; workflow left inactive |

## Stack

- **Postgres 16 + pgvector** — `stories` (now includes `relevance_score`, `qualifies`, `summary`, `analysis`), `dedup_log`
- **Sidecar (FastAPI)** — `POST /embed`, `POST /judge`, `POST /relevance`, `POST /summarize`, threshold GETs
- **n8n** — workflow orchestration (pinned image tag in `docker-compose.yml`). `n8n/workflows/ingest.json` is the main pipeline: 5 RSS feeds (`digital-strategy.ec.europa.eu`, Politico Europe, TechCrunch, The Verge, Help Net Security) → skip already-ingested URLs → dedup → relevance → summarize qualifying stories → save. `rank-issue.json` runs weekly, picks the top 15 qualifying stories not yet in an issue (by `relevance_score`), and stamps them with `issue_date`. `assemble-issue.json` runs right after: renders the latest `issue_date` batch into an email-safe HTML file at `out/issues/issue-<date>.html`, then — only if `SEND_EMAIL=true` and there's at least one story — emails it via the `n8n-nodes-base.emailSend` node using an `smtp` credential (`SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` in `.env` configure that credential in the n8n UI; `SMTP_FROM`/`SMTP_TO` are read directly by the node).

Ports: Postgres `5432`, sidecar `127.0.0.1:8001`, n8n `5679`.

## Quick start

```bash
cp .env.example .env
# set ANTHROPIC_API_KEY and change default passwords

docker compose up --build -d
curl -s http://127.0.0.1:8001/health
```

Import workflows from `n8n/workflows/` in the n8n UI (they are also mounted at `/data/workflows`).

### Existing Postgres volume

Fresh volumes pick up `UNIQUE (url)` from `postgres_init/02_schema.sql`. For an older volume:

```bash
docker compose exec -T postgres \
  psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  < scripts/migrate_stories_url_unique.sql
```

## Sidecar API

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Model + API key status |
| GET | `/thresholds/dedup` | `auto_distinct_below` / `auto_match_above` from `config/` |
| GET | `/thresholds/relevance` | `qualifying_threshold` from `config/` |
| POST | `/embed` | `{"text": "..."}` → 384-d normalized vector |
| POST | `/judge` | Ambiguous-band MATCH/DISTINCT (prompt in `scripts/llm_judge.py`) |
| POST | `/relevance` | 0–100 score + `qualifies` (prompt in `scripts/relevance_scorer.py`) |
| POST | `/summarize` | `summary` + `analysis` for a qualifying story (prompt in `scripts/summarizer.py`) |

n8n should call these endpoints instead of inlining Anthropic prompts.

## Offline harnesses

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r scripts/requirements.txt
# sidecar must be up for embedding-dependent scripts
python scripts/test_judge.py
python scripts/test_relevance.py
```

## Sidecar tests

```bash
# from repo root, with image build context
docker compose build sidecar
docker compose run --rm --no-deps sidecar pytest -q
```

![Sidecar tests passing](https://github.com/user-attachments/assets/fc9e130f-7a1c-4839-82d3-4f1e7dbe23d5)

Or locally (needs torch + model download):

```bash
cd sidecar
pip install -r requirements.txt
# copy or PYTHONPATH the judge/scorer modules — prefer docker compose run above
```

## Config
---

I build systems like this on contract — [hello@patricf.com](mailto:hello@patricf.com) · [patricf.com](https://patricf.com) · [Upwork](https://www.upwork.com/freelancers/~011c4532b0fb560f78)

- `config/dedup_thresholds.json` — similarity auto bands
- `config/relevance_threshold.json` — qualifying score (default 50)
- `fixtures/` — labelled eval sets and last run logs
