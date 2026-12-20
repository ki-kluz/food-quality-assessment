import os

import psycopg
import pytest

from foodqa.domain import assess_text
from foodqa.infrastructure.catalog import find_reference


def test_shared_category_weight_and_maximum_category():
    dsn = os.environ.get("FOODQA_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set FOODQA_TEST_DATABASE_URL to the seeded demonstration database")
    with psycopg.connect(dsn) as conn, conn.transaction(force_rollback=True):
        conn.execute("""INSERT INTO ingredient_category_link (ingredient_id, category_name)
                        VALUES ('b', 'Категория А')""")
        conn.execute("UPDATE ingredient_category SET weight = 90 WHERE name = 'Категория А'")
        a = find_reference(conn, "эталон а")
        b = find_reference(conn, "эталон б")
        assert a.category_weights == {"Категория А": 90}
        assert b.category_weights == {"Категория А": 90, "Категория Б": 50}
        result = assess_text("эталон а, эталон б", lambda name: find_reference(conn, name))
        assert result.score == 82
        assert [(r.ingredient, r.category, r.penalty) for r in result.reasons] == [
            ("эталон а", "Категория А", 9), ("эталон б", "Категория А", 9),
        ]
