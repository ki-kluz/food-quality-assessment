import re
from .embed import embed, vec
from . import matcher

async def upsert(conn, rec: dict):
    """rec: name, category, penalty, is_additive?, e_number?, aliases?[]"""
    name = rec["name"].strip().lower()
    pen = float(rec.get("penalty", 0))
    is_add = bool(rec.get("is_additive", re.fullmatch(r"e\d{3,4}[a-z]?", name.strip().lower()) is not None))
    if not 0 <= pen <= 100:
        raise ValueError("penalty")
    # Refresh existing entries without consuming a serial ID on every seed.
    args = (name, is_add, rec.get("e_number") or (name.upper() if is_add else None), pen)
    iid = await conn.fetchval(
        """UPDATE ingredient SET base_penalty=$4,is_additive=$2,e_number=$3,archived=false
           WHERE name=$1 RETURNING id""", *args)
    if iid is None:
        iid = await conn.fetchval(
            """INSERT INTO ingredient(name,is_additive,e_number,base_penalty) VALUES($1,$2,$3,$4)
               ON CONFLICT(name) DO UPDATE SET base_penalty=$4,is_additive=$2,e_number=$3,archived=false
               RETURNING id""", *args)
    cid = await conn.fetchval(
        "INSERT INTO ingredient_category(name) VALUES($1) ON CONFLICT(name) DO UPDATE SET name=$1 RETURNING id",
        rec["category"].strip().lower())
    await conn.execute("DELETE FROM ingredient_category_link WHERE ingredient_id=$1", iid)
    await conn.execute("INSERT INTO ingredient_category_link VALUES($1,$2)", iid, cid)
    aliases = [name] + [a.lower() for a in rec.get("aliases", [])]
    for a, v in zip(aliases, embed(aliases)):
        await conn.execute(
            """INSERT INTO ingredient_alias(ingredient_id,alias_text,language,is_primary,embedding)
               VALUES($1,$2,'ru',$3,$4::vector) ON CONFLICT(ingredient_id,alias_text) DO NOTHING""",
            iid, a, a == name, vec(v))
    matcher.reset()
