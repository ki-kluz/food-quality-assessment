CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS users(telegram_id bigint PRIMARY KEY);
CREATE TABLE IF NOT EXISTS assigned_admins(
  telegram_id bigint PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS blocked_users(
  telegram_id bigint PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS ingredient(
  id bigserial PRIMARY KEY, off_id varchar(128), name varchar(255) NOT NULL UNIQUE,
  is_additive boolean NOT NULL DEFAULT false, e_number varchar(16),
  base_penalty float8 NOT NULL DEFAULT 0 CHECK (base_penalty BETWEEN 0 AND 100), description text);
-- Исторические оценки продолжают ссылаться на прежний ID.
ALTER TABLE ingredient ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS ingredient_category(
  id bigserial PRIMARY KEY, name varchar(100) NOT NULL UNIQUE, weight float8 NOT NULL DEFAULT 100
    CONSTRAINT ingredient_category_weight_percent CHECK (weight BETWEEN 0 AND 100));
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='ingredient_category'::regclass
                 AND conname='ingredient_category_weight_percent') THEN
    RAISE EXCEPTION 'Legacy weights: review percentages with python -m app.migrate_weights (README)';
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS ingredient_category_link(
  ingredient_id bigint REFERENCES ingredient(id) ON DELETE CASCADE,
  category_id bigint REFERENCES ingredient_category(id) ON DELETE CASCADE,
  PRIMARY KEY(ingredient_id, category_id));
CREATE TABLE IF NOT EXISTS ingredient_alias(
  id bigserial PRIMARY KEY, ingredient_id bigint NOT NULL REFERENCES ingredient(id) ON DELETE CASCADE,
  alias_text varchar(255) NOT NULL, language varchar(8), is_primary boolean NOT NULL DEFAULT false,
  embedding vector(384) NOT NULL, UNIQUE(ingredient_id, alias_text));
CREATE INDEX IF NOT EXISTS alias_emb_idx ON ingredient_alias USING hnsw (embedding vector_cosine_ops);
CREATE TABLE IF NOT EXISTS assessment(
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
  score int NOT NULL, status varchar(16) NOT NULL, explanation text, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS assessment_user_idx ON assessment(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS assessment_item(
  id bigserial PRIMARY KEY, assessment_id bigint NOT NULL REFERENCES assessment(id) ON DELETE CASCADE,
  parent_item_id bigint REFERENCES assessment_item(id) ON DELETE CASCADE, position int NOT NULL,
  name varchar(255) NOT NULL, matched_name varchar(255), category_names text[] NOT NULL DEFAULT '{}',
  similarity real, penalty float8, ingredient_id bigint REFERENCES ingredient(id));
