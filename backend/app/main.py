import asyncio, asyncpg, pathlib, json, logging, re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, UploadFile, File, HTTPException, Body
from .admin import router as admin_router
from .stats import router as stats_router
from .matches import router as matches_router
from .profile import router as profile_router
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from . import service, llm, matcher, pipeline as P
from .auth import current_user, admin_user
from .catalog import upsert
from .schema import initialize
from .config import STATIC_DIR, INGREDIENTS_JS, DATABASE_URL, MAX_IMAGE, LLM_API_KEY, BOT_TOKEN, DEV_MODE, LLM_CLEAN, LLM_CLEAN_BELOW, UNRATED_SHARE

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
        await initialize(c)
    yield
    await app.state.pool.close()

app = FastAPI(title="FoodQA", lifespan=lifespan)
app.include_router(admin_router)
app.include_router(stats_router)
app.include_router(matches_router)
app.include_router(profile_router)

@app.get("/api/v1/me")
async def me(uid: int = Depends(current_user)):
    from .auth import is_admin
    return {"admin": await is_admin(app.state.pool, uid)}
app.add_middleware(GZipMiddleware, minimum_size=1024)
pool = lambda: app.state.pool

# Сначала исключаем обозначения добавок и витаминов, затем проверяем целые слова.
# B8 оставляем для совместимости со справочником ингредиентов.
_NUMBERED = P.NUMBERED_VITAMIN
_CODES = re.compile(rf"\b(?:[eе]\s?-?[0-9]{{3,4}}[a-dавсд]?|{_NUMBERED})\b", re.I)
_VITAMINS = re.compile(rf"\bвитамин(?:ы|а|ов)?(?:[\s,:;/(-]+{P.VITAMIN_CODE})+", re.I)
_BAD_VITAMIN = re.compile(r"\b(?:[abcdehkавсденк]|pp|рр)[0-9]+\b", re.I)
_WORDS = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9]+(?:[-‑–][a-zA-Zа-яА-ЯёЁ0-9]+)*")


def input_text(body: dict, *, preview=False) -> str:
    text = body.get("text")
    if not isinstance(text, str) or len(text) > 5000:
        raise HTTPException(422, "Введите состав текстом до 5000 символов и отправьте ещё раз.")
    from .ocr import repair_symbols
    text = repair_symbols(text)
    if preview and not text.strip():
        return ""
    check = _CODES.sub(" Е ", _VITAMINS.sub(" Е ", P.roman_labels(text, check=True)))
    if re.search(r"[^a-zA-ZА-Яа-яЁё0-9\s,;:.()\[\]/%+–—−‑«»„“”\"'-]", text):
        raise HTTPException(422, "Уберите недопустимые символы и отправьте состав ещё раз.")
    if _BAD_VITAMIN.search(check):
        raise HTTPException(422, "Проверьте обозначение витамина. Например, B12, D3 или K2.")
    if any(re.search("[a-zA-Z]", word) and not re.search("[А-Яа-яЁё]", word)
           for word in _WORDS.findall(check)):
        raise HTTPException(422, "Напишите английские слова по-русски и отправьте состав ещё раз.")
    if not re.search(r"[А-Яа-яЁё]", check):
        raise HTTPException(422, "Введите названия ингредиентов и отправьте состав ещё раз.")
    return text

@app.post("/api/v1/scans/text")
async def scan_text(body: dict = Body(...), uid: int = Depends(current_user)):
    return await service.assess(pool(), uid, input_text(body))

@app.post("/api/v1/scans/preview")
async def scan_preview(body: dict = Body(...), uid: int = Depends(current_user)):
    return {"flagged": await service.flagged(pool(), input_text(body, preview=True))}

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
    raws — тексты от нескольких OCR-движков. Возвращаем текст и показатели совпадений со словарём."""
    raws = [raws] if isinstance(raws, str) else list(raws)
    try:
        async with pool().acquire() as conn:
            idx = await matcher.get_index(conn)
        readings = [idx.refine(P.extract(P.normalize(r))) for r in raws if r.strip()]
        names = idx.merge(readings)
        if names:
            t = ", ".join(names)
            # merge сохраняет порядок основного чтения и добавляет находки в конец.
            primary = max(readings, key=lambda group: sum(bool(idx.find(n)) for n, _ in group))
            roles = service.role_indices(primary)
            if roles:
                rows = [{"id": i, "name": name, "parent_item_id":
                         primary[i][1] if i < len(primary) and primary[i][1] in roles else None}
                        for i, name in enumerate(names)]
                t = service.tree(rows)
            return t[:1].upper() + t[1:], matcher.CompositionQuality.measure(idx, names, raws)
    except Exception:
        log.exception("очистка распознанного текста не удалась")
    return (max(raws, key=len) if raws else ""), matcher.CompositionQuality(0, 0, 0, 0)


@app.post("/api/v1/scans/image")
async def scan_image(image: UploadFile = File(...), uid: int = Depends(current_user)):
    data = await image.read()                     # только в памяти: фото нигде не сохраняется (NFR-017)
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
    from .ocr import repair_ocr_letters
    separated = [P.separate_label_note(repair_ocr_letters(raw)) for raw in texts]
    texts = [P.strip_package_info(body) for body, _ in separated]
    notes = list(dict.fromkeys(note for _, note in separated if note))
    text, quality = await _clean_for_display(texts)
    known, total = quality.known, quality.total
    conf, reject = _judge(known, total, conf)
    ai_cleaned = False
    # Состав получился плохим (мало известных ингредиентов / шум / пусто) -> отдаём весь сырой OCR той же LLM на очистку
    poor = reject or not text.strip() or total < 3 or quality.coverage < LLM_CLEAN_BELOW
    if LLM_CLEAN and LLM_API_KEY and poor:
        try:
            # Не передаём предупреждение о следах в список ингредиентов даже при очистке LLM.
            cleaned = await llm.clean_composition(texts)
            if cleaned:
                t2, candidate = await _clean_for_display([repair_ocr_letters(cleaned)])
                ai_cleaned = (
                    candidate.total >= 2
                    and candidate.known / candidate.total
                    >= quality.known / max(quality.total, 1)
                )
                log.info("LLM-очистка: было %d из %d, стало %d из %d, разных %d → %d, точных %d → %d, выбран %s",
                         known, total, candidate.known, candidate.total, quality.unique, candidate.unique,
                         quality.exact, candidate.exact, "LLM" if ai_cleaned else "OCR")
                if ai_cleaned:
                    text, known, total = t2, candidate.known, candidate.total
                    conf, reject = _judge(known, total, max(conf, round(0.9 * known / total, 2)))
        except Exception:
            log.exception("LLM-очистка OCR не удалась, остаёмся с исходным результатом")
    log.info("OCR итог: известных %d из %d, уверенность %.2f%s", known, total, conf, ", отклонено как шум" if reject else "")
    if reject or not text.strip() or conf == 0:
        raise HTTPException(422, "Текст не найден. Переснимите фото крупнее или введите состав текстом.")
    result = {"text": P.roman_labels(text), "confidence": conf, "ai_cleaned": ai_cleaned}
    if notes:
        result["label_note"] = " / ".join(notes)
    return result

@app.post("/api/v1/scans/{aid}/explain")
async def explain(aid: int, uid: int = Depends(current_user)):
    async with pool().acquire() as c:
        r = await service.get_result(c, aid, uid)
        if r["explanation"]:
            return {"explanation": r["explanation"], "data": _parse(r["explanation"])}
        try:
            text = await llm.explain(r)
        except Exception:
            log.exception("llm.explain не удался")
            raise HTTPException(503, "Объяснение временно недоступно")
        await c.execute("UPDATE assessment SET explanation=$1 WHERE id=$2", text, aid)
        return {"explanation": text, "data": _parse(text)}

@app.get("/api/v1/history")
async def history(limit: int = 50, offset: int = 0, uid: int = Depends(current_user)):
    rows = await pool().fetch(
        "SELECT id, score, created_at FROM assessment WHERE user_id=$1 ORDER BY created_at DESC LIMIT $2 OFFSET $3",
        uid, min(limit, 100), offset)
    its = await pool().fetch(
        "SELECT assessment_id, id, parent_item_id, name, ingredient_id FROM assessment_item WHERE assessment_id = ANY($1) ORDER BY position",
        [r["id"] for r in rows])
    by = {}
    for i in its:
        by.setdefault(i["assessment_id"], []).append(i)
    return {"items": [{"id": r["id"], "ts": int(r["created_at"].timestamp() * 1000), "score": r["score"],
                       "rated": service.unknown_share(by.get(r["id"], [])) < UNRATED_SHARE,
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
                if not {"name", "category", "penalty"} <= rec.keys():
                    raise ValueError
                await upsert(c, rec)
            except Exception:
                raise HTTPException(422, f"Неверная структура файла (строка {n})")
    return {"message": "Изменения применены", "count": len(items)}

@app.put("/api/v1/admin/categories/{name}")
async def admin_category(name: str, weight: float = Body(..., embed=True), uid: int = Depends(admin_user)):
    if not 0 <= weight <= 100:
        raise HTTPException(422, "Вес должен быть от 0 до 100")
    await pool().execute("UPDATE ingredient_category SET weight=$1 WHERE name=$2", weight, name.lower())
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
