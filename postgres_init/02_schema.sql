CREATE TABLE IF NOT EXISTS stories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    outlet TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('official', 'news')),
    publish_date DATE NOT NULL,
    body TEXT NOT NULL,
    embedding VECTOR(384) NOT NULL,
    issue_date DATE,
    relevance_score SMALLINT,
    relevance_justification TEXT,
    qualifies BOOLEAN,
    summary TEXT,
    analysis TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS stories_embedding_idx ON stories USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS stories_publish_date_idx ON stories (publish_date);

CREATE TABLE IF NOT EXISTS dedup_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_title TEXT NOT NULL,
    candidate_url TEXT NOT NULL,
    compared_story_id UUID REFERENCES stories(id),
    compared_story_title TEXT,
    stage SMALLINT NOT NULL CHECK (stage IN (0, 1, 2)),
    similarity REAL,
    decision TEXT NOT NULL CHECK (decision IN ('MATCH', 'DISTINCT')),
    reasoning TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON COLUMN dedup_log.stage IS '0 = no prior stories to compare against (auto DISTINCT); 1 = decided by similarity threshold alone; 2 = decided by LLM judge in the ambiguous band';
