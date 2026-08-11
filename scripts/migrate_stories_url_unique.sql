-- Apply to existing Postgres volumes that were created before stories.url was UNIQUE.
-- Fresh installs get this from 02_schema.sql; run manually against an old volume:
--   docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" < scripts/migrate_stories_url_unique.sql

DELETE FROM stories a
USING stories b
WHERE a.url = b.url
  AND a.created_at < b.created_at;

ALTER TABLE stories ADD CONSTRAINT stories_url_key UNIQUE (url);
