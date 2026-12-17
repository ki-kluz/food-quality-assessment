"""Нормализация и разбор состава (FR-028…FR-047). Чистый Python, без зависимостей."""
import re

END_MARKERS = ["пищевая ценность", "энергетическая ценность", "изготовитель", "производитель",
               "гост", "ту", "срок годности", "условия хранения", "не ?рекомендуется", "рекомендуемое суточное",
               "противопоказан\\w*", "хранить", "масса нетто", "объем", "дата изготовления", "дата производства",
               "калорийность", "содержание кофеина",
               "все пищевые добавки", "пищевые добавки разрешены", "пищевая и энергетическая", "энергетическая ценность", "пищевая ценность",
               "срок годности", "изготовлено", "изготовитель", "условия хранения", "белок", "белки", "углеводы"]
_END = re.compile(r"\b(?:" + "|".join(END_MARKERS) + r")\b")

def _fix_ocr_slips(t: str) -> str:
    """Типовые ошибки OCR, которые видны по грамматике, а не по словарю."""
    t = re.sub(r"\b([а-я]{4,}(?:ая|ой))\s+ль\b", r"\1 соль", t)           # «натриевая ль цикламовая…» -> «натриевая соль …» («со» потеряно)
    t = re.sub(r"\b([а-я]{4,})ая\s+(кислоты)\b", r"\1ой \2", t)
    t = re.sub(r"\b([а-я]{4,}ая)\s+кислот\b(?!\s*[ы])", r"\1 кислота", t)               # «лимонная кислот» -> «лимонная кислота» (обрезан хвост)            # «цикламовая кислоты» -> «цикламовой кислоты» (согласуем окончание)
    return t


def normalize(text: str) -> str:
    t = _fix_ocr_slips(_fix_scripts(text.lower().replace("ё", "е")))
    t = re.sub(r"\b[eе]\s?-?(\d{3,4})([a-dавс]?)\b", lambda m: "e" + m.group(1) + {"а": "a", "в": "b", "с": "c"}.get(m.group(2), m.group(2)), t)   # E211 / Е211 / Е150а -> e211 / e150a
    t = re.sub(r"(?<![a-zа-я])[вb]\s+т\s*[.,]\s*ч\s*\.?\s*(?:[вb8]\s+)?", " ", t)       # «(в т.ч. в гуаране)» → «(гуаране)»
    # начальный маркер; допускаем латинские «двойники» (COCTAB, cocтав) — OCR их путает постоянно
    m = re.search(r"(?<![а-яa-z])(?:[сc][оo0][сc][тt][аa][вb]|ингредиенты)(?: продукта)?\s*:?\s*", t)
    had_start = bool(m)
    if m:
        t = t[m.end():]
    m = _END.search(t)                                           # конечный маркер
    if m:
        t = t[:m.start()]
    sent = re.compile(r"(?:(?<=[а-яa-z]{4})|(?<=\)))\.\s+(?=[а-яa-z])")
    if had_start:
        m = sent.search(t)                                       # конец перечня: «…красители каротины. Натуральный кофеин…»
        if m:
            t = t[:m.start()]
    else:
        # Маркера «состав» не нашли (OCR его исказил или он за кадром). Раньше резали по первой же точке и теряли
        # весь состав: остаётся только название («…ПАСТЕРИЗОВАННЫЙ.»). Теперь берём предложение с наибольшим числом запятых.
        parts = sent.split(t)
        if len(parts) > 1:
            t = max(parts, key=lambda s: s.count(","))
    t = t.replace(";", ",")                                      # OCR часто читает запятую как «;»
    t = t.replace("}", ")").replace("]", ")")                    # закрывающая скобка, прочитанная как } или ]
    t = re.sub(r"[^a-zа-я0-9\s,\-():]", " ", t)
    t = re.sub(r"(^|[,(])\s*\d\s+(?=[а-я])", r"\1 ", t)     # «, 8 соль» → «, соль»
    t = re.sub(r"(?<=[а-я])\s+\d(?:\s+\d)*(?=\s+(?!замещ)[а-я])", " ", t)   # «фиксатор 8 2 окраски» → «фиксатор окраски» (но «3 замещенный» остаётся)
    t = _drop_unmatched_open(t)
    t = _colon_to_comma(t)
    return re.sub(r"\s+", " ", t).strip()


def _drop_unmatched_open(s: str) -> str:
    """OCR часто теряет «)» (читает её как «;», «!», «}» или не видит вовсе). Незакрытая «(» заглатывает весь остаток
    состава в одну вложенность, и разбор его выбрасывает. Убираем «(», которым не нашлась пара: элементы внутри
    остаются, просто как соседние, а не вложенные."""
    stack, bad = [], set()
    for i, c in enumerate(s):
        if c == "(":
            stack.append(i)
        elif c == ")" and stack:
            stack.pop()
    bad.update(stack)
    return "".join(" " if i in bad else c for i, c in enumerate(s)) if bad else s

def split_top(s: str) -> list[str]:
    out, depth, cur, words_in = [], 0, [], 0
    for c in s:
        if c == "(":
            depth += 1; words_in = 0
        elif c == ")":
            depth = max(0, depth - 1)
        elif depth and c == " ":
            words_in += 1
        if c == "," and depth and words_in > 14:               # скобка так и не закрылась (OCR) — не даём ей «съесть» остаток списка
            depth = 0
        if c == "," and depth == 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(c)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]

def extract(s: str, parent: int | None = None, acc: list | None = None) -> list[tuple[str, int | None]]:
    """Плоский список (имя, индекс родителя). В скобки заходим только если там перечень через запятую;
    «(цитрусовый)» или «(тип Груша)» — это уточнение, а не отдельный ингредиент."""
    acc = [] if acc is None else acc
    for it in split_top(s):
        if ":" in it and (it.find("(") == -1 or it.find(":") < it.find("(")) and it.split(":", 1)[1].strip():
            it = it.split(":", 1)[1].strip()          # «консервант: нитрит натрия» -> «нитрит натрия» (хвостовое «:» от OCR не трогаем)
        it = it.replace(":", " ")
        i, j = it.find("("), it.rfind(")")
        name = re.sub(r"[()]", "", it[:i] if i > -1 else it).strip()
        idx = parent
        if name:
            acc.append((name, parent)); idx = len(acc) - 1
        if i > -1:
            inner = it[i + 1: j if j > i else len(it)]
            if len(split_top(inner)) > 1:
                extract(inner, idx, acc)
            else:
                one = re.sub(r"[()]", "", inner).strip()
                if one:                                   # «антиокислитель (аскорбиновая кислота)»: кандидат; refine оставит его,
                    acc.append(("\x00" + one, idx))       # только если он есть в словаре («(цитрусовый)» отбросится)
    return acc


def _colon_to_comma(s: str) -> str:
    """«консервант: нитрит натрия» (префикс из одного слова) — категория, оставляем двоеточие для extract.
    «краситель каротины: натуральный кофеин» (2+ слов до двоеточия) — это точка, прочитанная как «:»: делаем запятой."""
    out, last = [], 0
    for m in re.finditer(r":\s*(?=[a-zа-я])", s):
        seg = re.split(r"[,()]", s[last:m.start()])[-1]
        if len(seg.split()) >= 2:
            out.append(s[last:m.start()] + ", ")
            last = m.end()
    out.append(s[last:])
    return "".join(out)


# Символы, которыми OCR заменяет русские буквы. Украинская «і», турецкая «ı» в русском тексте не бывают — всегда «и».
_UKR = str.maketrans({"і": "и", "ї": "и", "ı": "и", "є": "е", "ґ": "г", "ў": "у", "ѝ": "и"})
# Латинские буквы внутри русского слова — всегда ошибка OCR. Сначала настоящие «двойники», потом похожие по форме.
_LAT = str.maketrans({**dict(zip("aceopxy", "асеорху")), "i": "и", "u": "и", "n": "п", "r": "г", "k": "к", "m": "м", "t": "т", "h": "н"})


def _fix_scripts(s: str) -> str:
    s = s.translate(_UKR)

    def word(m):
        w = m.group(0)
        return w.translate(_LAT) if re.search(r"[а-я]", w) and re.search(r"[a-z]", w) else w      # «L-карнитин», «b6» не трогаем: там слово чисто латинское
    return re.sub(r"[a-zа-я]+", word, s)