CREATE TABLE ingredient (
    id text PRIMARY KEY,
    normalized_name text NOT NULL UNIQUE CHECK (normalized_name <> ''),
    base_penalty numeric NOT NULL CHECK (base_penalty BETWEEN 0 AND 100)
);

CREATE TABLE ingredient_category (
    name text PRIMARY KEY,
    weight numeric NOT NULL CHECK (weight BETWEEN 0 AND 100)
);

CREATE TABLE ingredient_category_link (
    ingredient_id text NOT NULL REFERENCES ingredient(id),
    category_name text NOT NULL REFERENCES ingredient_category(name),
    PRIMARY KEY (ingredient_id, category_name)
);
