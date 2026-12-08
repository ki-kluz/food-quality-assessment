import json
from decimal import Decimal
from pathlib import Path

import psycopg

from foodqa.domain import IngredientReference


FIXTURE_PATH = Path(__file__).resolve().parents[4] / "docs/fixtures/text-assessment.json"


def demo_references() -> dict[str, IngredientReference]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"),
                      parse_float=Decimal, parse_int=Decimal)
    return {name: IngredientReference(**fields)
            for name, fields in data["references"].items()}


def find_reference(connection: psycopg.Connection, name: str) -> IngredientReference | None:
    rows = connection.execute(
        """
        SELECT i.id, i.base_penalty, c.name, c.weight
        FROM ingredient AS i
        JOIN ingredient_category_link AS l ON l.ingredient_id = i.id
        JOIN ingredient_category AS c ON c.name = l.category_name
        WHERE i.normalized_name = %s
        """,
        (name,),
    ).fetchall()
    if not rows:
        return None
    reference_id, base_penalty, _, _ = rows[0]
    return IngredientReference(reference_id, base_penalty,
                               {category: weight for _, _, category, weight in rows})
