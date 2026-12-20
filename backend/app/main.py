import asyncio, asyncpg, pathlib, json, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from . import service, llm, matcher, pipeline as P
from .auth import current_user, admin_user
from .catalog import upsert
from .config import SCHEMA_FILE, STATIC_DIR, INGREDIENTS_JS, DATABASE_URL, MAX_IMAGE, LLM_API_KEY, BOT_TOKEN, DEV_MODE, LLM_CLEAN, LLM_CLEAN_BELOW, UNRATED_SHARE

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("foodqa")

@asynccontextmanager
async def lifespan(app):
    if not LLM_API_KEY:
        log.warning("LLM_API_KEY пуст: кнопка «Подробности от ИИ» работать не будет (распознавание состава это не затрагивает)")
    from .ocr import warmup
    asyncio.get_running_loop().run_in_executor(None, warmup)     # грузим модели EasyOCR в фоне
    if not BOT_TOKEN or ":" not in BOT_TOKEN:
        log.warning("BOT_TOKEN выглядит неверно: подпись Telegram проверяться не сможет (работает только DEV_MODE)")
    if DEV_MODE:
        log.warning("DEV_MODE=true: заголовок X-Dev-User принимается без подписи. Для боевого режима выключите.")
    app.state.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
    async with app.state.pool.acquire() as c:
        await c.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    yield
    await app.state.pool.close()

app = FastAPI(title="FoodQA", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
pool = lambda: app.state.pool

def input_text(body: dict) -> str:
    text = body.get("text")
    if not isinstance(text, str):
        raise HTTPException(422, "Введите состав текстом и отправьте его ещё раз.")
    return text


@app.post("/api/v1/scans/text")
async def scan_text(body: dict = Body(...), uid: int = Depends(current_user)):
    return await service.assess(pool(), uid, input_text(body))

@app.post("/api/v1/scans/preview")
async def scan_preview(body: dict = Body(...), uid: int = Depends(current_user)):
    return {"flagged": await service.flagged(pool(), input_text(body))}

def _parse(t):
    try:
        return json.loads(t.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
    except Exception:
        return None

def _sniff(b: bytes) -> bool:
    """Тип по сигнатуре, а не по заголовку: в WebView Telegram content-type у фото бывает пустым."""
    return b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n"

@app.get("/api/v1/health")
async def health():
    ok_db = True
    try:
        await pool().fetchval("SELECT 1")
    except Exception:
        ok_db = False
    return {"db": ok_db, "llm_key_for_ai_explain": bool(LLM_API_KEY), "dev_mode": DEV_MODE}

def _judge(known: int, total: int, conf: float):
    """Насколько результат похож на состав, а не на шум. -> (уверенность, отвергнуть_ли).
    Словарь небольшой, поэтому «неизвестные» бывают и у нормальных составов; отвергаем только явный мусор."""
    if total >= 8 and known / total < 0.15:
        return 0.0, True
    if total >= 5 and known / total < 0.3:
        return min(conf, 0.3), False            # фронт покажет «Проверьте текст», а не будет оценивать сам
    return conf, False


async def _clean_for_display(raws):
    """Показываем в «Распознанном тексте» только состав (без рекламы, предупреждений и таблицы пищевой ценности).
    raws — тексты от нескольких OCR-движков: объединяем найденные ингредиенты. -> (текст, известных, всего)."""
    raws = [raws] if isinstance(raws, str) else list(raws)
    try:
        async with pool().acquire() as conn:
            idx = await matcher.get_index(conn)
        names = idx.merge([idx.refine(P.extract(P.normalize(r))) for r in raws if r.strip()])
        if names:
            t = ", ".join(names)
            return t[:1].upper() + t[1:], sum(1 for n in names if idx.find(n)), len(names)
    except Exception:
        log.exception("очистка распознанного текста не удалась")
    return (max(raws, key=len) if raws else ""), 0, 0


@app.post("/api/v1/scans/image")
async def scan_image(image: UploadFile = File(...), uid: int = Depends(current_user)):
    data = await image.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "Фото слишком большое. Загрузите файл до 10 МБ.")
    if not _sniff(data):
        raise HTTPException(415, "Загрузите фото в формате JPG или PNG.")
    from .ocr import run_ocr_multi
    try:
        texts, conf = await asyncio.to_thread(run_ocr_multi, data)
    except Exception:
        log.exception("OCR не смог обработать фото")
        raise HTTPException(422, "Фото не удалось проанализировать. Введите состав текстом.")
    finally:
        del data
    log.info("OCR: движков %d, символов %s, уверенность %.2f", len(texts), [len(x) for x in texts], conf)
    text, known, total = await _clean_for_display(texts)
    conf, reject = _judge(known, total, conf)
    ai_cleaned = False
    # Состав получился плохим (мало известных ингредиентов / шум / пусто) -> отдаём весь сырой OCR той же LLM на очистку
    poor = reject or not text.strip() or total < 3 or known / max(total, 1) < LLM_CLEAN_BELOW
    if LLM_CLEAN and LLM_API_KEY and poor:
        try:
            cleaned = await llm.clean_composition(texts)
            if cleaned:
                t2, k2, n2 = await _clean_for_display([cleaned])
                log.info("LLM-очистка: было %d из %d, стало %d из %d", known, total, k2, n2)
                # принимаем, только если стало лучше (по доле и по числу известных), иначе оставляем как было
                if n2 >= 2 and k2 / n2 >= known / max(total, 1):
                    text, known, total, ai_cleaned = t2, k2, n2, True
                    conf, reject = _judge(known, total, max(conf, round(0.9 * known / total, 2)))
        except Exception:
            log.exception("LLM-очистка OCR не удалась, остаёмся с исходным результатом")
    log.info("OCR итог: известных %d из %d, уверенность %.2f%s", known, total, conf, ", отклонено как шум" if reject else "")
    if reject or not text.strip() or conf == 0:
        raise HTTPException(422, "Текст не найден. Переснимите фото крупнее или введите состав текстом.")
    return {"text": text, "confidence": conf, "ai_cleaned": ai_cleaned}

@app.post("/api/v1/scans/{aid}/explain")
async def explain(aid: int, uid: int = Depends(current_user)):
    async with pool().acquire() as c:
        r = await service.get_result(c, aid, uid)
    if llm.valid_explanation(r["explanation"], r["score"]):
        text = r["explanation"]
    else:
        try:
            text = await llm.explain(r)
        except Exception:
            log.exception("llm.explain не удался")
            raise HTTPException(503, "Объяснение временно недоступно")
        if not llm.valid_explanation(text, r["score"]):
            raise HTTPException(503, "Объяснение временно недоступно")
        saved = await pool().fetchval(
            "UPDATE assessment SET explanation=$1 WHERE id=$2 AND user_id=$3 RETURNING id",
            text, aid, uid)
        if saved is None:
            raise HTTPException(404, "Проверка не найдена")
    return {"explanation": text, "data": _parse(text)}

@app.get("/api/v1/history")
async def history(limit: int = 50, offset: int = 0, uid: int = Depends(current_user)):
    rows = await pool().fetch(
        "SELECT id, score, created_at FROM assessment WHERE user_id=$1 ORDER BY created_at DESC, id DESC LIMIT $2 OFFSET $3",
        uid, max(0, min(limit, 100)), max(0, offset))
    its = await pool().fetch(
        "SELECT assessment_id, id, parent_item_id, name, ingredient_id FROM assessment_item WHERE assessment_id = ANY($1) ORDER BY position",
        [r["id"] for r in rows])
    by = {}
    for i in its:
        by.setdefault(i["assessment_id"], []).append(i)
    return {"items": [{"id": r["id"], "ts": int(r["created_at"].timestamp() * 1000), "score": r["score"],
                       "rated": sum(1 for i in by.get(r["id"], []) if not i["ingredient_id"]) / max(1, len(by.get(r["id"], []))) < UNRATED_SHARE,
                       "list": service.tree(by.get(r["id"], []))} for r in rows]}

@app.get("/api/v1/history/{aid}")
async def history_one(aid: int, uid: int = Depends(current_user)):
    async with pool().acquire() as c:
        return await service.get_result(c, aid, uid)

@app.delete("/api/v1/history/{aid}")
async def history_del(aid: int, uid: int = Depends(current_user)):
    await pool().execute("DELETE FROM assessment WHERE id=$1 AND user_id=$2", aid, uid)
    return {"ok": True}

@app.delete("/api/v1/history")
async def history_clear(uid: int = Depends(current_user)):
    await pool().execute("DELETE FROM assessment WHERE user_id=$1", uid)
    return {"ok": True}

@app.get("/api/v1/rules")
async def rules(uid: int = Depends(current_user)):
    rows = await pool().fetch(
        """SELECT c.name, c.weight, MIN(i.base_penalty) lo, MAX(i.base_penalty) hi
           FROM ingredient_category c JOIN ingredient_category_link l ON l.category_id=c.id
           JOIN ingredient i ON i.id=l.ingredient_id GROUP BY c.id ORDER BY hi DESC, c.name""")
    return {"items": [{"category": r["name"], "weight": r["weight"], "min": r["lo"], "max": r["hi"]} for r in rows]}

@app.post("/api/v1/admin/ingredients")      # FR-088…FR-099
async def admin_ingredients(items: list[dict] = Body(...), uid: int = Depends(admin_user)):
    async with pool().acquire() as c, c.transaction():
        for n, rec in enumerate(items, 1):
            try:
                if (not isinstance(rec.get("is_additive"), bool)
                        or type(rec.get("penalty")) not in (int, float)
                        or any(not isinstance(rec.get(k), str) or not rec[k].strip()
                               for k in ("name", "category"))
                        or not isinstance(rec.get("aliases", []), list)
                        or any(not isinstance(a, str) or not a.strip() for a in rec.get("aliases", []))):
                    raise ValueError
                await upsert(c, rec)
            except Exception:
                raise HTTPException(422, f"Неверная структура файла (строка {n})")
    return {"message": "Изменения применены", "count": len(items)}

@app.put("/api/v1/admin/categories/{name}")
async def admin_category(name: str, weight: float = Body(..., embed=True, strict=True), uid: int = Depends(admin_user)):
    if not 0 <= weight <= 100:
        raise HTTPException(422, "Вес должен быть от 0 до 100")
    updated = await pool().fetchval(
        "UPDATE ingredient_category SET weight=$1 WHERE name=$2 RETURNING id", weight, name.strip().lower())
    if updated is None:
        raise HTTPException(404, "Категория не найдена")
    return {"message": "Изменения применены"}

@app.get("/db/ingredients.js", include_in_schema=False)
async def ingredients_js():
    """Словарь для демо-режима фронта (index.html подключает ../db/ingredients.js)."""
    return FileResponse(INGREDIENTS_JS, media_type="text/javascript")

class CachedStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        if path.startswith("assets/"):
            r.headers["Cache-Control"] = "public, max-age=2592000, immutable"
        else:  # html/css/js: всегда сверяться с сервером, чтобы правки были видны сразу
            r.headers["Cache-Control"] = "no-cache"
        return r

app.mount("/", CachedStatic(directory=str(STATIC_DIR), html=True), name="static")