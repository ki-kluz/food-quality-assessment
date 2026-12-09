"""Load the synthetic text-assessment fixture into a local demonstration database."""

import os

import psycopg

from foodqa.infrastructure.catalog import demo_references, find_reference


def seed_demo(dsn: str) -> None:
    with psycopg.connect(dsn) as connection:
        # This loader also bootstraps revision 001 before later migrations run.
        has_display_name = connection.execute("""
            SELECT EXISTS (SELECT 1 FROM pg_attribute
                           WHERE attrelid = 'ingredient'::regclass
                           AND attname = 'display_name' AND NOT attisdropped)
        """).fetchone()[0]
        for name, reference in demo_references().items():
            if has_display_name:
                connection.execute(
                    """INSERT INTO ingredient (id, normalized_name, base_penalty, display_name)
                       VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (reference.id, name, reference.base_penalty, name),
                )
            else:
                connection.execute(
                    """INSERT INTO ingredient (id, normalized_name, base_penalty)
                       VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                    (reference.id, name, reference.base_penalty),
                )
            for category, weight in reference.category_weights.items():
                connection.execute(
                    """INSERT INTO ingredient_category (name, weight)
                       VALUES (%s, %s) ON CONFLICT DO NOTHING""",
                    (category, weight),
                )
                connection.execute(
                    """INSERT INTO ingredient_category_link (ingredient_id, category_name)
                       VALUES (%s, %s) ON CONFLICT DO NOTHING""",
                    (reference.id, category),
                )
            if find_reference(connection, name) != reference:
                raise ValueError(f"Demo reference conflicts with existing catalog: {name}")


if __name__ == "__main__":
    seed_demo(os.environ["FOODQA_DATABASE_URL"])
