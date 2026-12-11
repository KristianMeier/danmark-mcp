-- Køres automatisk af PostgreSQL, første gang databasen starter med et tomt volume.
-- Én række = ét opslag, som en AI (eller du) har lavet gennem serveren.

CREATE TABLE opslag (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- nummer, som databasen selv tæller op
    tidspunkt   timestamptz NOT NULL DEFAULT now(),
    kanal       text        NOT NULL CHECK (kanal IN ('http', 'stdio')), -- hvordan klienten er forbundet
    vaerktoej   text        NOT NULL,                             -- f.eks. get_data
    parametre   jsonb       NOT NULL DEFAULT '{}',                -- f.eks. {"table_id": "FOLK1A", ...}
    status      text        NOT NULL CHECK (status IN ('ok', 'fejl')),
    svar        text        NOT NULL DEFAULT '',                  -- den tekst, AI'en fik tilbage
    varighed_ms integer     NOT NULL CHECK (varighed_ms >= 0)
);

-- Gør det hurtigt at vise de nyeste opslag først
CREATE INDEX opslag_tidspunkt_idx ON opslag (tidspunkt DESC);
