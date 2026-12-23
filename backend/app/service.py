import asyncio, re
from datetime import datetime, timezone
from fastapi import HTTPException
from rapidfuzz import fuzz
from . import pipeline as P, matcher
from .config import SIM_THRESHOLD, UNRATED_SHARE, FUZZY_LEX_MIN
from .scoring import Reference, calculate
from .embed import embed, vec

INFO = """SELECT i.id, i.name, i.base_penalty, COALESCE(MAX(c.weight),100) AS weight,
 COALESCE(array_agg(c.name ORDER BY c.weight DESC, c.name) FILTER (WHERE c.name IS NOT NULL), '{}') AS cats
 FROM ingredient i LEFT JOIN ingredient_category_link l ON l.ingredient_id=i.id
 LEFT JOIN ingredient_category c ON c.id=l.category_id WHERE i.id=$1 GROUP BY i.id"""

def lexically_close(name: str, alias: str) -> bool:
    """Нейросеть находит «похожее по смыслу» даже для бессмыслицы. Принимаем такое совпадение, только если слова
    ещё и похожи по буквам (аскорбиновая к-та ~ аскорбиновая кислота). Латиницу (английские названия) не режем."""
    a, b = matcher.norm(name), matcher.norm(alias)
    return bool(re.search(r"[a-z]", a)) or fuzz.partial_ratio(a, b) >= FUZZY_LEX_MIN


async def match_one(conn, name: str, fuzzy: bool = True):
    hit = (await matcher.get_index(conn)).find(name)
    if hit:
        iid, alias, sim = hit
    else:
        if not fuzzy or matcher.looks_like_gibberish(name):
            return None
        v = (await asyncio.to_thread(embed, [name]))[0]          # запасной вариант: близость по смыслу
        row = await conn.fetchrow(
            """SELECT ingredient_id, alias_text, 1-(embedding <=> $1::vector) AS sim
               FROM ingredient_alias ORDER BY embedding <=> $1::vector LIMIT 1""", vec(v))
        if not row or row["sim"] < SIM_THRESHOLD or not lexically_close(name, row["alias_text"]):
            return None
        iid, alias, sim = row["ingredient_id"], row["alias_text"], float(row["sim"])
    info = await conn.fetchrow(INFO, iid)
    return {"iid": info["id"], "matched": alias, "sim": float(sim),
            "ref": Reference(iid, info["base_penalty"], info["weight"]), "cats": list(info["cats"])}

def tree(rows) -> str:
    """Плоский список -> «молоко, наполнитель (кусочки, сахар), …» с вложенностью."""
    kids = {}
    for r in rows:
        kids.setdefault(r["parent_item_id"], []).append(r)
    f = lambda r: r["name"] + (" (" + ", ".join(f(x) for x in kids[r["id"]]) + ")" if r["id"] in kids else "")
    return ", ".join(f(r) for r in kids.get(None, []))

FUNCTIONAL_ROLES = {
    "подсластитель",
    "подсластители",
    "краситель",
    "красители",
    "консервант",
    "консерванты",
    "эмульгатор",
    "эмульгаторы",
    "стабилизатор",
    "стабилизаторы",
    "антиокислитель",
    "антиокислители",
    "антиоксидант",
    "антиоксиданты",
    "регулятор кислотности",
    "регуляторы кислотности",
    "усилитель вкуса и аромата",
    "усилители вкуса и аромата",
    "загуститель",
    "загустители",
    "разрыхлитель",
    "разрыхлители",
    "фиксатор окраски",
    "фиксаторы окраски",
    "агент влагоудерживающий",
    "влагоудерживающий агент",
}


def role_indices(flat):
    """Только заголовки с разобранным содержимым, не самостоятельные добавки."""
    return {parent for _, parent in flat
            if parent is not None and flat[parent][0] in FUNCTIONAL_ROLES}


def scored_rows(rows):
    parents = {r["parent_item_id"] for r in rows if r["parent_item_id"] is not None}
    return [r for r in rows if r["id"] not in parents or r["name"] not in FUNCTIONAL_ROLES]


def unknown_share(rows):
    active = scored_rows(rows)
    return sum(not r["ingredient_id"] for r in active) / max(1, len(active))


def payload(aid, score, ts, rows, explanation=None):
    active = scored_rows(rows)
    known = [r for r in active if r["ingredient_id"]]
    cat = lambda r: ", ".join(r["category_names"])
    neg = sorted((r for r in known if (r["penalty"] or 0) > 0), key=lambda r: -r["penalty"])[:3]
    bad = {r["ingredient_id"] for r in known if (r["penalty"] or 0) > 0}
    parents = {r["parent_item_id"] for r in rows if r["parent_item_id"]}
    pos, seen = [], set()
    for r in known:
        if r["ingredient_id"] not in bad and r["ingredient_id"] not in seen and r["id"] not in parents:
            seen.add(r["ingredient_id"]); pos.append(r)
    unknown = [r["name"] for r in active if not r["ingredient_id"]]
    return {"id": aid, "score": score, "ts": int(ts.timestamp() * 1000),
            "ingredients": [r["name"] for r in rows],
            "positives": [{"name": r["name"], "category": cat(r)} for r in pos[:3]],
            "negatives": [{"name": r["name"], "category": cat(r), "pen": r["penalty"]} for r in neg],
            "full": tree(rows), "unknown": unknown, "unknownShare": len(unknown) / max(1, len(active)),
            "rated": len(unknown) / max(1, len(active)) < UNRATED_SHARE, "explanation": explanation}

def structured_label(text: str) -> bool:
    """Скобки, кавычки и тире обозначают уточнения внутри названий."""
    return bool(re.search(r"[()«»„“”\"']|\s[-–—−]\s", text))


async def assess(pool, uid: int, text: str) -> dict:
    if not 1 <= len(text) <= 5000:
        raise HTTPException(422, "Состав должен быть от 1 до 5000 символов. Отправьте его ещё раз.")
    norm = P.normalize(text, ocr=False)
    flat = P.extract(norm) if len(norm) >= 3 else []
    if not flat:
        raise HTTPException(422, "Не удалось прочитать состав. Отправьте его ещё раз.")
    async with pool.acquire() as conn:
        flat = (await matcher.get_index(conn)).refine_manual(flat, structured=structured_label(text))
        cache, items = {}, []
        for name, parent in flat:
            if name not in cache:
                cache[name] = await match_one(conn, name, fuzzy=False)
            items.append((name, parent, cache[name]))
        roles = role_indices(flat)
        active = [item for i, item in enumerate(items) if i not in roles]
        known = {m["iid"]: m for _, _, m in active if m}          # FR-059: уникальные
        unk = [n for n, _, m in active if not m]
        if not known and all(matcher.looks_like_gibberish(n) for n in unk):
            raise HTTPException(422, "Это не похоже на состав продукта. Проверьте текст или введите его заново.")
        if not known:
            # Строим обычный результат без записи в историю. Индексы нужны только для tree().
            rows = [{"id": pos, "parent_item_id": parent, "name": name, "ingredient_id": None}
                    for pos, (name, parent, _) in enumerate(items)]
            return payload(None, 0, datetime.now(timezone.utc), rows)

        rated = len(unk) / max(1, len(active)) < UNRATED_SHARE
        score, penalties = calculate([m["ref"] if m else None for _, _, m in active])
        # Вернуть штрафы на исходные позиции для хранения дерева в истории.
        values = iter(penalties)
        charges = [0 if i in roles else next(values) for i in range(len(items))]
        if not rated:
            score = 0
        async with conn.transaction():
            await conn.execute("INSERT INTO users(telegram_id) VALUES($1) ON CONFLICT DO NOTHING", uid)
            a = await conn.fetchrow("INSERT INTO assessment(user_id,score,status) VALUES($1,$2,'EVALUATED') RETURNING id,created_at", uid, score)
            ids = []
            for pos, (name, parent, m) in enumerate(items):
                ids.append(await conn.fetchval(
                    """INSERT INTO assessment_item(assessment_id,parent_item_id,position,name,matched_name,
                       category_names,similarity,penalty,ingredient_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) RETURNING id""",
                    a["id"], ids[parent] if parent is not None else None, pos, name, m and m["matched"],
                    m["cats"] if m else [], m and m["sim"], charges[pos] if m else None, m and m["iid"]))
        return await get_result(conn, a["id"], uid)

async def get_result(conn, aid: int, uid: int) -> dict:
    a = await conn.fetchrow("SELECT * FROM assessment WHERE id=$1 AND user_id=$2", aid, uid)  # NFR-015
    if not a:
        raise HTTPException(404, "Проверка не найдена")
    rows = await conn.fetch("SELECT * FROM assessment_item WHERE assessment_id=$1 ORDER BY position", aid)
    return payload(aid, a["score"], a["created_at"], rows, a["explanation"])

async def flagged(pool, text: str) -> list[str]:
    """Названия ингредиентов со штрафом — для оранжевой подсветки в «Распознанном тексте»."""
    norm = P.normalize(text[:5000], ocr=False); out = []
    if len(norm) < 3:
        return out
    async with pool.acquire() as conn:
        index = await matcher.get_index(conn)
        flat = index.refine_manual(P.extract(norm), structured=structured_label(text))
        roles = role_indices(flat)
        for i, (name, _) in enumerate(flat):
            if i in roles:
                continue
            m = await match_one(conn, name, fuzzy=False)    # подсветка при наборе — без нейросети, чтобы не тормозить
            if m and m["ref"].base > 0 and m["ref"].weight > 0:
                out.append(name)
    return out
