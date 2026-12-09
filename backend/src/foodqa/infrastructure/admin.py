import psycopg
from psycopg.rows import dict_row

from foodqa.application.admin import BadCatalog, BadRules, ImportIngredient, Rules


def read_catalog(dsn: str) -> dict:
    with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ingredients = conn.execute("""
            SELECT i.id, i.display_name AS name, i.is_e_additive, i.base_penalty,
                   ARRAY(SELECT l.category_name FROM ingredient_category_link l
                         WHERE l.ingredient_id = i.id ORDER BY l.category_name) AS categories
            FROM ingredient i ORDER BY i.display_name, i.id
        """).fetchall()
        categories = conn.execute("SELECT name, weight FROM ingredient_category ORDER BY name").fetchall()
        return {"ingredients": ingredients, "categories": categories}


def lock_catalog(conn: psycopg.Connection) -> None:
    # Serialize administrative writes while normal MVCC scans continue reading.
    conn.execute("""LOCK TABLE ingredient, ingredient_category, ingredient_category_link
                    IN SHARE ROW EXCLUSIVE MODE""")


def replace_links(conn: psycopg.Connection, ingredient_id: str, categories: list[str]) -> None:
    conn.execute("DELETE FROM ingredient_category_link WHERE ingredient_id = %s", (ingredient_id,))
    conn.execute("""INSERT INTO ingredient_category_link (ingredient_id, category_name)
                    SELECT %s, unnest(%s::text[])""", (ingredient_id, categories))


def import_catalog(dsn: str, records: list[tuple[int, ImportIngredient, str]]) -> None:
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        lock_catalog(conn)
        owners = dict(conn.execute(
            "SELECT normalized_name, id FROM ingredient WHERE normalized_name = ANY(%s::text[])",
            ([key for _, _, key in records],),
        ).fetchall())
        for line, item, key in records:
            if key in owners and owners[key] != item.id:
                raise BadCatalog(line)
            try:
                conn.execute("""
                    INSERT INTO ingredient (id, display_name, normalized_name, base_penalty, is_e_additive)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET display_name = EXCLUDED.display_name,
                        normalized_name = EXCLUDED.normalized_name, base_penalty = EXCLUDED.base_penalty,
                        is_e_additive = EXCLUDED.is_e_additive
                """, (item.id, item.name, key, item.base_penalty, item.is_e_additive))
                for category in item.categories:
                    conn.execute("""INSERT INTO ingredient_category (name, weight) VALUES (%s, %s)
                                    ON CONFLICT (name) DO UPDATE SET weight = EXCLUDED.weight""",
                                 (category.name, category.weight))
                replace_links(conn, item.id, [cat.name for cat in item.categories])
            except (psycopg.IntegrityError, psycopg.DataError, psycopg.errors.ProgramLimitExceeded) as exc:
                raise BadCatalog(line) from exc


def update_rules(dsn: str, rules: Rules) -> None:
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        lock_catalog(conn)
        try:
            for cat in rules.categories:
                if not conn.execute("UPDATE ingredient_category SET weight = %s WHERE name = %s",
                                    (cat.weight, cat.name)).rowcount:
                    raise BadRules
            for item in rules.ingredients:
                if not conn.execute("UPDATE ingredient SET base_penalty = %s WHERE id = %s",
                                    (item.base_penalty, item.id)).rowcount:
                    raise BadRules
                replace_links(conn, item.id, item.categories)
        except (psycopg.IntegrityError, psycopg.DataError) as exc:
            raise BadRules from exc
