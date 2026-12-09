ALTER TABLE ingredient ADD COLUMN display_name text,
                       ADD COLUMN is_e_additive boolean NOT NULL DEFAULT false;

UPDATE ingredient SET display_name = normalized_name,
                      is_e_additive = normalized_name ~ '^e[0-9]{3,4}[a-z]?$';

ALTER TABLE ingredient ALTER COLUMN display_name SET NOT NULL,
                       ADD CHECK (btrim(display_name) <> '');
