-- Brings a database made with an older schema.sql up to date without losing anything.
-- Safe to run more than once:
--     psql "$DATABASE_URL" -f upgrade.sql
-- (python seed.py would also do it, but it wipes the database back to the sample family.)

-- "Remember it differently?": the story another version answers
ALTER TABLE stories ADD COLUMN IF NOT EXISTS reply_to TEXT REFERENCES stories (id) ON DELETE SET NULL;

-- "Forgot password?" links
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_hash TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_expires TIMESTAMPTZ;


-- ---------- The real map ----------
-- pins are latitude and longitude now, not a spot on a drawing.
-- Places pinned on the old drawing need pinning again from the Map page.

ALTER TABLE places ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION;
ALTER TABLE places ADD COLUMN IF NOT EXISTS lng DOUBLE PRECISION;
ALTER TABLE places DROP COLUMN IF EXISTS map_x;
ALTER TABLE places DROP COLUMN IF EXISTS map_y;
ALTER TABLE journeys DROP COLUMN IF EXISTS path;


-- ---------- Removing a place, story or record cleans up after itself ----------

DO $$
DECLARE
    link RECORD;
BEGIN
    FOR link IN
        SELECT * FROM (VALUES
            ('journeys', 'from_place', 'places',  'CASCADE'),
            ('journeys', 'to_place',   'places',  'CASCADE'),
            ('journeys', 'story_id',   'stories', 'SET NULL'),
            ('events',   'story_id',   'stories', 'SET NULL'),
            ('stories',  'place_id',   'places',  'SET NULL')
        ) AS t (tbl, col, target, rule)
    LOOP
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS %I', link.tbl, link.tbl || '_' || link.col || '_fkey');
        EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES %I (id) ON DELETE ' || link.rule,
                       link.tbl, link.tbl || '_' || link.col || '_fkey', link.col, link.target);
    END LOOP;
END $$;


-- ---------- Each story belongs to the tree it was shared in ----------

ALTER TABLE stories ADD COLUMN IF NOT EXISTS family_id TEXT REFERENCES families (id) ON DELETE CASCADE;

-- older stories: the tree their main person is drawn on, preferring the tree of the
-- place it happened and a tree the teller belongs to
WITH RECURSIVE line (family_id, person_id) AS (
    SELECT family_id, root_id FROM family_branches
    UNION
    SELECT l.family_id, pa.child_id FROM line l JOIN parents pa ON pa.parent_id = l.person_id
), tree AS (
    SELECT family_id, person_id FROM line
    UNION
    SELECT l.family_id, p.spouse_id FROM line l JOIN people p ON p.id = l.person_id WHERE p.spouse_id IS NOT NULL
    UNION
    SELECT family_id, person_id FROM members WHERE role <> 'pending'
)
UPDATE stories s SET family_id = (
    SELECT t.family_id
    FROM story_subjects ss JOIN tree t ON t.person_id = ss.person_id
    WHERE ss.story_id = s.id
    ORDER BY ss.position,
             t.family_id IS NOT DISTINCT FROM (SELECT pl.family_id FROM places pl WHERE pl.id = s.place_id) DESC,
             EXISTS (SELECT 1 FROM members m WHERE m.family_id = t.family_id AND m.person_id = s.teller_id) DESC,
             t.family_id
    LIMIT 1)
WHERE s.family_id IS NULL;

-- a story about nobody on any tree couldn't be seen by anyone, so it can't stay without a tree
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM stories WHERE family_id IS NULL) THEN
        ALTER TABLE stories ALTER COLUMN family_id SET NOT NULL;
    ELSE
        RAISE NOTICE 'Some stories are about nobody on any tree, so they have no family yet: %',
            (SELECT string_agg(id, ', ') FROM stories WHERE family_id IS NULL);
    END IF;
END $$;


-- ---------- A tree's own interview questions ----------

CREATE TABLE IF NOT EXISTS family_questions (
    id        SERIAL PRIMARY KEY,
    family_id TEXT NOT NULL REFERENCES families (id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    text      TEXT NOT NULL
);


-- ---------- Invite links that only work for the person they were sent to ----------
-- Before, anyone with the tree's code could take a pending spot by typing that name.

ALTER TABLE members ADD COLUMN IF NOT EXISTS invite_token TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS members_invite_token_key ON members (invite_token);
UPDATE members SET invite_token = replace(gen_random_uuid()::text, '-', '')
WHERE role = 'pending' AND invite_token IS NULL;


-- ---------- Sample family: match the pictures now included ----------
-- Only touches rows that still hold the original sample values.

UPDATE stories SET audio = NULL, audio_length = NULL
WHERE id = 'ruths-first-winter' AND audio = 'audio/ruths-first-winter.mp3';
UPDATE records SET alt = 'St. Brigid''s Church on Henry and Margaret''s wedding day'
WHERE id = 'sullivan-wedding' AND alt = 'Henry and Margaret on the church steps on their wedding day';
UPDATE records SET alt = 'The lake cabin and its dock on the water'
WHERE id = 'lake-cabin' AND alt = 'The Miller family on the dock at the lake cabin';
UPDATE records SET people_label = 'The Millers'
WHERE id = 'lake-cabin' AND people_label = '3 people tagged';
