-- Brings a database made with an older schema.sql up to date without losing anything.
-- Safe to run more than once:
--     psql "$DATABASE_URL" -f upgrade.sql
-- (python seed.py would also do it, but it wipes the database back to the sample family.)

-- "Remember it differently?": the story another version answers
ALTER TABLE stories ADD COLUMN IF NOT EXISTS reply_to TEXT REFERENCES stories (id) ON DELETE SET NULL;

-- "Forgot password?" links
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_hash TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_expires TIMESTAMPTZ;

-- places added from a story don't have a spot on the map yet
ALTER TABLE places ALTER COLUMN map_x DROP NOT NULL;
ALTER TABLE places ALTER COLUMN map_y DROP NOT NULL;
