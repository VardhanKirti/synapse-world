-- Runs once, on first container start with an empty data volume (per
-- postgres image's docker-entrypoint-initdb.d convention).
CREATE EXTENSION IF NOT EXISTS vector;
