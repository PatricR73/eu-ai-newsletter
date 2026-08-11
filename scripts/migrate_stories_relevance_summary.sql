-- Apply to existing Postgres volumes that predate the relevance/summary columns on stories.
-- Fresh installs get this from 02_schema.sql; run manually against an old volume:
--   docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" < scripts/migrate_stories_relevance_summary.sql

ALTER TABLE stories ADD COLUMN IF NOT EXISTS relevance_score SMALLINT;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS relevance_justification TEXT;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS qualifies BOOLEAN;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS summary TEXT;
ALTER TABLE stories ADD COLUMN IF NOT EXISTS analysis TEXT;
