from datetime import datetime

from psycopg import Connection
from psycopg.rows import dict_row

from foodqa.domain import Assessment


PAGE_SIZE = 5
SUMMARY = "id::text AS id, created_at, score, ingredients"


def save_assessment(connection: Connection, owner: int, text: str, assessment: Assessment) -> None:
    connection.execute(
        """INSERT INTO assessment (telegram_user_id, raw_input, ingredients, score)
           VALUES (%s, %s, %s, %s)""",
        (owner, text, assessment.ingredients, assessment.score),
    )


def list_assessments(connection: Connection, owner: int,
                     cursor: tuple[datetime, int] | None) -> list[dict]:
    query = f"SELECT {SUMMARY} FROM assessment WHERE telegram_user_id = %s"
    params = (owner,)
    if cursor is not None:
        query += " AND (created_at, id) < (%s, %s)"
        params += cursor
    query += " ORDER BY created_at DESC, assessment.id DESC LIMIT %s"
    with connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(query, (*params, PAGE_SIZE + 1)).fetchall()


def get_assessment(connection: Connection, owner: int, entry_id: int) -> dict | None:
    with connection.cursor(row_factory=dict_row) as rows:
        return rows.execute(
            f"""SELECT {SUMMARY}, raw_input FROM assessment
                WHERE telegram_user_id = %s AND id = %s""",
            (owner, entry_id),
        ).fetchone()


def delete_assessment(connection: Connection, owner: int, entry_id: int) -> bool:
    return connection.execute(
        "DELETE FROM assessment WHERE telegram_user_id = %s AND id = %s", (owner, entry_id)
    ).rowcount == 1


def clear_assessments(connection: Connection, owner: int) -> None:
    connection.execute("DELETE FROM assessment WHERE telegram_user_id = %s", (owner,))
