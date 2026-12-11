-- Knowledge base for the WW2 story maker. Loaded by `warstories load-seed`.
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS places (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    county      text,
    local_unit  text,
    geom        geography(Point, 4326) NOT NULL,
    data        jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS places_geom_idx ON places USING gist (geom);

CREATE TABLE IF NOT EXISTS chapters (id text PRIMARY KEY, data jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS paths    (id text PRIMARY KEY, data jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS images   (id text PRIMARY KEY, data jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS sources  (id text PRIMARY KEY, data jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS settings (id text PRIMARY KEY, data jsonb NOT NULL);

-- Chapters rewritten by the optional AI writer, so each branch is written once.
CREATE TABLE IF NOT EXISTS written_chapters (
    key         text PRIMARY KEY,
    chapter_id  text NOT NULL,
    text        text NOT NULL,
    model       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Results of `warstories verify-images` (Wikimedia Commons licence check and download).
CREATE TABLE IF NOT EXISTS image_checks (
    id          text PRIMARY KEY,
    status      text NOT NULL,
    local_file  text,
    licence     text,
    url         text,
    detail      text,
    checked_at  timestamptz NOT NULL DEFAULT now()
);
