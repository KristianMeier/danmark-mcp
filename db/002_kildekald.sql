-- Ændring ("migration") fra dengang hjemmesiden kom til: gem også, hvilke kilder serveren spurgte,
-- f.eks. [{"kilde": "Statistikbanken", "hvad": "data FOLK1A", "fra_cache": false, "ms": 210}]
--
-- Filerne i db/ køres kun automatisk i en tom database. Har du allerede en, så kør filen selv:
--   docker compose exec db psql -U danmark -d danmark -f /docker-entrypoint-initdb.d/002_kildekald.sql

ALTER TABLE opslag ADD COLUMN IF NOT EXISTS kildekald jsonb NOT NULL DEFAULT '[]';
