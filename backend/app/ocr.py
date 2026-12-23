"""Распознавание состава по фото: EasyOCR (ru+en) + подготовка картинки + словарная коррекция.

Что умеет сверх «голого» EasyOCR (проверено на банке энергетика: светлый текст на чёрном, изогнутая поверхность):
  1. Полярность. EasyOCR учили на тёмном тексте по светлому. Если фон тёмный — картинку инвертируем
     (на банке это подняло долю верно прочитанных слов с 58% до 76%). Если непонятно — читаем оба варианта
     и берём тот, где больше слов из словаря ингредиентов.
  2. Параметры порогов/контраста под мелкий текст (+6 п.п.).
  3. Сборка строк «с отслеживанием» — устойчива к наклону и изгибу текста на цилиндрах.
  4. Словарная коррекция: «КОЗЕИН» → «кофеин», «СЛАБИЛИЗАТОРЫ» → «стабилизаторы», латинские буквы внутри
     русских слов → кириллица.
Без бинаризации и без сильного денойза: на мелком тексте они «съедают» буквы.
"""
import json, logging, os, pathlib, re, shutil, statistics, subprocess, time
import cv2, numpy as np
from .config import INGREDIENTS_JS as _JS
from .pipeline import VITAMIN_CODE, roman_labels

log = logging.getLogger("foodqa.ocr")
_reader = None
_VOCAB = None
_EXTRA = "состав ингредиенты замещенный орто-фосфат смоляных эфиры кислот ортофосфат натрия калия кальция магния твердой злаковых культур содержит содержать следы".split()
# латиница внутри русского слова — всегда ошибка OCR. «Двойники» (A→А, c→с, ...) и буквы, на которые OCR путает кириллицу
# на мелком шрифте: «и» читается как «i»/«u», «п» как «n», «г» как «r», «к» как «k».
_LAT2CYR = str.maketrans({**dict(zip("ABCEHKMOPTXYaceopxy", "АВСЕНКМОРТХУасеорху")),
                         "i": "и", "u": "и", "n": "п", "r": "г", "k": "к", "m": "м", "t": "т", "h": "н"})
_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+(?:-[A-Za-zА-Яа-яЁё]+)*")


def _get():
    global _reader
    if _reader is None:
        import easyocr
        _reader = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    return _reader


def warmup():
    """Загружает модели заранее, чтобы первый запрос пользователя не висел."""
    _get(); _vocab()


# ───────────────────────── словарь ─────────────────────────
def _vocab():
    global _VOCAB
    if _VOCAB is None:
        words = set(_EXTRA)
        try:
            t = _JS.read_text(encoding="utf-8")
            for r in json.loads(t[t.index("["): t.rindex("]") + 1]):
                for a in [r["n"]] + r["a"]:
                    words.update(w for w in re.findall(r"[а-я]+(?:-[а-я]+)*", a.lower().replace("ё", "е")) if len(w) >= 4)
        except Exception as e:                       # без словаря OCR работает, просто без коррекции
            log.warning("словарь для коррекции не загружен: %s", e)
        _VOCAB = (words, sorted(words))
    return _VOCAB


# Не путать предлог с обозначением витамина в списках «витамины B12, C».
# Восстанавливаем дефис только у известных пар префикса и названия.
_OCR_PREFIX = re.compile(
    r"\b(?:l(?=[\s‑–—-]+(?:карнитин|цистеин)\b)|d(?=[\s‑–—-]+(?:глюкуронолактон|тагатоза|аллюлоза)\b))"
    r"(?:\s*[-‑–—]\s*|\s+)", re.I
)
_OCR_C = re.compile(
    rf"\bвитамин(?:ы|а|ов)?\b(?:[\s,:;/(-]+{VITAMIN_CODE})+"
    r"|(?P<prep>\bc\b)(?=\s+[а-яё]{2,})", re.I
)


def repair_symbols(text: str) -> str:
    """Заменяем похожие символы только в подтверждённых словарём словах."""
    if "@" not in text and "0" not in text:
        return text
    words, _ = _vocab()

    def fix(m):
        raw = m[0]
        if not re.search("[а-яё]", raw, re.I):
            return raw
        word = raw.replace("@", "а").replace("0", "о")
        return word if word.lower().replace("ё", "е") in words else raw

    return re.sub(r"(?<![\w@])[а-яё0@]+(?![\w@])", fix, text, flags=re.I)


def repair_ocr_letters(text: str) -> str:
    """Исправление двойников только в тексте с фото, включая ответ LLM."""
    def fix_word(m):
        word = m[0]
        if re.search(r"[А-Яа-яЁё]", word) and not re.match(r"^[A-Za-z]-", word):
            return word.translate(_LAT2CYR)
        return word

    text = re.sub(r"\bколер\s*[lі]\b", "колер I", text, flags=re.I)
    text = _WORD.sub(fix_word, roman_labels(repair_symbols(text)))
    text = _OCR_PREFIX.sub(lambda m: m[0][0] + "-", text)
    return _OCR_C.sub(lambda m: m[0].translate(_LAT2CYR) if m["prep"] else m[0], text)


def correct(text: str) -> str:
    """Исправляет типичные ошибки OCR по словарю ингредиентов. Слова, похожие на словарные, подменяются;
    неизвестные и короткие слова не трогаем."""
    words, lst = _vocab()
    if not lst:
        return text
    try:
        from rapidfuzz import fuzz, process
    except ImportError:
        return text

    def fix(m):
        w = m.group(0)
        if re.match(r"^[A-Za-z]-[а-яё]", w, re.I):         # «L-карнитин», «D-рибоза» — латинский префикс это часть названия
            return w
        if re.search(r"[А-Яа-яЁё]", w):              # «СОCAВ» (латинские C, A внутри русского слова) → «СОСАВ»
            w = w.translate(_LAT2CYR)
        lw = w.lower().replace("ё", "е")
        if len(lw) < 5 or lw in words:
            return w
        r = process.extractOne(lw, lst, scorer=fuzz.ratio, score_cutoff=76 if len(lw) >= 6 else 80)
        if not r:
            return w
        c = r[0]
        return c.upper() if w.isupper() else (c.capitalize() if w[0].isupper() else c)
    return _WORD.sub(fix, roman_labels(repair_symbols(text)))


def _quality(text: str) -> float:
    """Доля символов, попавших в слова из словаря — чем больше, тем осмысленнее распознанный текст."""
    words, _ = _vocab()
    toks = re.findall(r"[а-я]+(?:-[а-я]+)*", text.lower().replace("ё", "е"))
    tot = sum(len(t) for t in toks) or 1
    return sum(len(t) for t in toks if t in words) / tot


# ───────────────────────── подготовка картинки ─────────────────────────
def _scale(g):
    m = max(g.shape)
    k = 1600 / m if m < 1600 else (2000 / m if m > 2000 else 1.0)      # больше 2000 px на CPU не нужно (память/время)
    k = min(k, 3.0)
    if abs(k - 1) > 0.05:
        g = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
    return g


def _variants(img):
    """[(название, картинка)] в порядке попыток. Контраст НЕ усиливаем (CLAHE на банке снизил качество)."""
    g = _scale(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    mean = float(g.mean())
    if mean < 110:                      # тёмный фон, светлый текст
        return [("inverted", 255 - g)]
    if mean > 150:                      # светлый фон, тёмный текст
        return [("normal", g)]
    return [("normal", g), ("inverted", 255 - g)]


# ───────────────────────── сборка строк ─────────────────────────
def _lines(res):
    """Рамки EasyOCR -> текст в порядке чтения. Слова идём слева направо и «прицепляем» к строке, чей последний
    слог рядом по высоте: так наклон и изгиб текста (банки, бутылки) не перемешивают соседние строки."""
    it = []
    for box, txt, _c in res:
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        t = txt.strip()
        if t:
            it.append({"t": t, "x0": min(xs), "x1": max(xs), "cy": (min(ys) + max(ys)) / 2, "h": max(ys) - min(ys)})
    if not it:
        return ""
    hmed = statistics.median(i["h"] for i in it) or 1
    it.sort(key=lambda i: i["x0"])
    lines = []
    for b in it:
        best = None
        for L in lines:
            last = L[-1]
            gap = b["x0"] - last["x1"]
            if gap < -0.5 * hmed or gap > 20 * hmed:
                continue
            dy = abs(b["cy"] - last["cy"])
            if dy < 0.65 * max(b["h"], last["h"], hmed * 0.8) and (best is None or dy < best[0]):
                best = (dy, L)
        if best:
            best[1].append(b)
        else:
            lines.append([b])
    lines.sort(key=lambda L: statistics.mean(i["cy"] for i in L))
    out = ""
    for L in lines:
        line = " ".join(i["t"] for i in L)
        if out.endswith("-") and line[:1].islower():          # перенос слова: «микроорга- низмы»
            out = out[:-1] + line
        else:
            out += (" " if out else "") + line
    return out


def _read(g, **extra):
    kw = dict(paragraph=False, canvas_size=max(g.shape) + 64,
              text_threshold=0.6, low_text=0.3, contrast_ths=0.3, adjust_contrast=0.7)
    kw.update(extra)
    res = _get().readtext(g, **kw)
    if not res:
        return "", 0.0
    return _lines(res), float(sum(r[2] for r in res) / len(res))


def _sharpen(g):
    """Лёгкая нерезкая маска: после апскейла мелкий текст размыт, это возвращает краям буквы чёткость."""
    blur = cv2.GaussianBlur(g, (0, 0), 1.2)
    return cv2.addWeighted(g, 1.6, blur, -0.6, 0)


def _fallback(img):
    """Запасные попытки, если основной проход дал мало осмысленного текста (мелкий шрифт, маленькое фото,
    непонятная полярность). [(название, картинка, доп. параметры EasyOCR)]"""
    g0 = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    m = max(g0.shape)
    big = cv2.resize(g0, None, fx=min(3.0, 2400 / m), fy=min(3.0, 2400 / m), interpolation=cv2.INTER_LANCZOS4) if m < 2400 else g0
    big = _sharpen(big)
    beam = dict(mag_ratio=1.5, decoder="beamsearch", beamWidth=5)       # детектор видит мелкий текст лучше, декодер точнее
    return [("big-inv", 255 - big, beam), ("big", big, beam)]


# Запасные попытки по умолчанию ВЫКЛЮЧЕНЫ: на тесте с банкой они съели ~90 с и результат не улучшили. OCR_FALLBACK=1 в .env включает.
USE_FALLBACK = os.environ.get("OCR_FALLBACK", "0") == "1"
GOOD_ENOUGH = 0.55      # доля «словарных» символов, после которой запасные попытки не нужны
MIN_CHARS = 60


def run_ocr(data: bytes) -> tuple[str, float]:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)   # EXIF-ориентацию OpenCV учитывает
    if img is None:
        raise ValueError("bad image")
    best = ("", 0.0, -1.0, "")

    def attempt(name, g, extra):
        nonlocal best
        t0 = time.perf_counter()
        txt, conf = _read(g, **extra)
        q = _quality(txt)
        log.info("OCR вариант %s: %d символов, conf=%.2f, словарь=%.2f, %.1f с", name, len(txt), conf, q, time.perf_counter() - t0)
        score = q * len(txt)
        if score > best[2]:
            best = (txt, conf, score, name)

    for name, g in _variants(img):
        attempt(name, g, {})
    # слабый результат (пусто, «i», мало слов из словаря) -> пробуем крупнее/резче, с обеими полярностями
    for name, g, extra in (_fallback(img) if USE_FALLBACK else []):
        txt, conf, score, _n = best
        if len(txt) >= MIN_CHARS and _quality(txt) >= GOOD_ENOUGH:
            break
        attempt(name, g, extra)
    txt = correct(best[0])
    q = _quality(txt)
    log.info("OCR выбран вариант %s", best[3])
    log.info("OCR сырой текст: %s", txt)
    # уверенность для интерфейса: смесь уверенности самой модели и доли «осмысленных» слов
    return txt, round(min(1.0, 0.5 * best[1] + 0.5 * q), 2)



# Второй движок выключен по умолчанию. Включение: OCR_TESSERACT=1 в .env + tesseract-ocr и tesseract-ocr-rus в Dockerfile (apt).
USE_TESSERACT = os.environ.get("OCR_TESSERACT", "0") == "1"


def _tess(img) -> str:
    """Tesseract — отдельная программа (apt: tesseract-ocr + tesseract-ocr-rus), мы просто запускаем её командой.
    Отлично читает ровные светлые этикетки; на тёмных и изогнутых банках EasyOCR обычно лучше — поэтому их объединяем."""
    exe = shutil.which("tesseract")
    if not exe:
        log.warning("Tesseract не установлен — работает только EasyOCR")
        return ""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    k = min(3.0, max(1.0, 2200 / max(g.shape)))
    g = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    if g.mean() < 110:                                         # светлый текст на тёмном фоне -> инвертируем
        g = 255 - g
    g = cv2.copyMakeBorder(g, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)   # поля: у края картинки Tesseract теряет текст
    ok, png = cv2.imencode(".png", g)
    r = subprocess.run([exe, "stdin", "stdout", "-l", "rus", "--psm", "6"], input=png.tobytes(),
                       capture_output=True, timeout=60, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    return r.stdout.decode("utf-8", "ignore")


def run_ocr_multi(data: bytes) -> tuple[list[str], float]:
    """Тексты от всех движков (EasyOCR первым) и уверенность EasyOCR. Падение одного движка не роняет второй."""
    texts, conf = [], 0.0
    try:
        t_easy, conf = run_ocr(data)
        texts.append(t_easy)
    except Exception:
        log.exception("EasyOCR не смог обработать фото")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if USE_TESSERACT else None
    if img is not None:
        try:
            t0 = time.perf_counter()
            t_tess = correct(_tess(img))
            log.info("OCR tesseract: %d символов, %.1f с", len(t_tess), time.perf_counter() - t0)
            log.info("OCR tesseract сырой текст: %s", t_tess)
            if t_tess.strip():
                texts.append(t_tess)
                conf = conf or 0.5                               # EasyOCR ничего не дал, а Tesseract прочитал
        except Exception:
            log.exception("Tesseract не смог обработать фото")
    if not any(t.strip() for t in texts):
        raise ValueError("no text")
    return texts, conf