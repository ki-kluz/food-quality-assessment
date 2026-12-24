"""Нормализация и разбор состава (FR-028…FR-047). Чистый Python, без зависимостей."""
import re

END_MARKERS = [r"пищевая\s+и\s+энерг[еи]тическая(?:\s+ценность)?", r"пищевая\s+ценность",
               r"пищевая(?!\s+(?:соль|сода|добавка|кислота|клетчатка|йодированная|каменная|выварочная|поваренная)\b)",
               "энергетическая ценность", "изготовитель", "производитель",
               "гост", "ту", "срок годности", "условия хранения", "не ?рекомендуется", "рекомендуемое суточное",
               "противопоказан\\w*", "хранить", "масса нетто", "объем", "дата изготовления", "дата производства",
               "калорийность", "содержание кофеина",
               "все пищевые добавки", "пищевые добавки разрешены",
               "срок годности", "изготовлено", "изготовитель", "условия хранения",
               # «Соевый белок» — ингредиент. «Белки — 12,5 г» — строка пищевой ценности.
               r"(?:белок|белки|углеводы)(?=\s*[:–—-]?\s*\d+(?:[.,]\d+)?\s*(?:мг|г|g)\b)"]
_END = re.compile(r"\b(?:" + "|".join(END_MARKERS) + r")\b")

NUMBERED_VITAMIN = r"[bв](?:1|2|3|5|6|7|8|9|12)|[dд][23]|[kк][12]"
VITAMIN_CODE = rf"(?:[abcdehkавсденк]|pp|рр|{NUMBERED_VITAMIN})\b"
_CODES = rf"{VITAMIN_CODE}(?:[\s,;/]+(?:витамины?\s+)?{VITAMIN_CODE})*"
_VITAMINS = re.compile(rf"\b(витамины?)\b[\s,:;]*(?:\(\s*({_CODES})\s*\)|({_CODES}))")
VITAMIN_GROUP = re.compile(rf"витамины?(?: {VITAMIN_CODE})+")


def _group_vitamins(m: re.Match) -> str:
    """Коды относятся к витаминам, а после последнего кода может не быть запятой."""
    codes = " ".join(re.findall(VITAMIN_CODE, re.sub(r"витамины?\s+", "", m[2] or m[3])))
    name = "витамины" if " " in codes else m[1]
    separator = "," if re.match(r"\s+[a-zа-я]", m.string[m.end():]) else ""
    return f"{name} {codes}{separator}"

_PACK_INFO = re.compile(
    r"\b(?:контекст упаковки|описание продукта|наименование продукта|цена|стоимость|"
    r"масса нетто|вес нетто|изготовитель|производитель|адрес производства|"
    r"изготовлено (?:по заказу|в)|упаковано|упаковщик|импортер|импортёр)\b"
    r"|(?<![\w.,])\d+(?:[.,]\d+)?\s*(?:₽|руб(?:лей|ля|ль)?\b|р\.)"
    r"|(?:^|(?<=[.!?\n]))[ \t]*\d+(?:[.,]\d+)?\s*(?:кг|г|мл|л)\b(?=\s*(?:[.]|$))", re.I
)


def strip_package_info(text: str) -> str:
    """Убираем хвост этикетки, сохраняя количества внутри перечня."""
    start = re.search(r"\b(?:[сc][оo0][сc][тt][аa][вb]|ингредиенты)\b\s*:?\s*", text, re.I)
    offset = start.end() if start else 0
    for m in _PACK_INFO.finditer(text, offset):
        prefix = text[offset:m.start()].rstrip()
        # Отдельная подпись в скобках после точки относится к упаковке целиком.
        note = re.search(r"(?:[.!?]|\n)\s*\([^()]*$", prefix)
        if note:
            return text[:offset + note.start()].rstrip()
        if prefix.endswith("(") and not m[0][0].isdigit():
            prefix = prefix[:-1].rstrip()
        if prefix.count("(") != prefix.count(")"):
            continue
        if not prefix and start:
            continue
        return text[:offset] + prefix.rstrip(" ,;.")
    return text


def separate_label_note(text: str) -> tuple[str, str]:
    """Отделяем примечание после состава, даже если OCR потерял точку перед ним."""
    start = re.search(r"\b(?:состав|ингредиенты)\b\s*:?\s*", text, re.I)
    offset = start.end() if start else 0
    note = re.compile(r"\b(?:может\s+содержать|(?:не\s+)?содержит|аллергены(?=\s*:))\b", re.I)
    match = note.search(text, offset)
    if not match or not text[offset:match.start()].strip(" .,:;"):
        return text, ""
    if not start and re.search(r"\b(?:пищевая ценность|условия хранения)\b", text[:match.start()], re.I):
        return text, ""
    before = text[:match.start()].rstrip(" ,;.")
    tail = text[match.start():]
    tail = re.split(r"\b(?:пищевая|энергетическая|срок годности|условия хранения|изготовитель|гост)\b",
                    tail, maxsplit=1, flags=re.I)[0].strip(" ,;:")
    return before, tail


# Римские номера допустимы только у конкретных ингредиентов.
_ROMAN = re.compile(
    r"\b(?:(колер)\s*(iv|iii|ii|i|[1-4])\b"
    r"|(пирофосфаты?|[еe]450)\s*(?:\((i{1,3}|iv|vi{0,3})\)|(i{1,3}|iv|vi{0,3})\b)"
    r"|(мука(?: пшеничная)?(?: хлебопекарная)?)\s+(ii?|[12])\s+сорта\b)", re.I
)


def roman_labels(text, *, check=False):
    def replace(m):
        head = m[1] or m[3] or m[6]
        code = m[2] or m[4] or m[5] or m[7]
        if code.isdigit():
            code = ("I", "II", "III", "IV")[int(code)-1]
        return head + " " + ("номер" if check else code.upper()) + (" сорта" if m[6] else "")
    return _ROMAN.sub(replace, text)


def _fix_ocr_slips(t: str) -> str:
    """Типовые ошибки OCR, которые видны по грамматике, а не по словарю."""
    t = re.sub(r"\bqgtab\b\s*[:;]?", "состав: ", t)
    t = re.sub(r"\bаскорбиновая\s+жспота\b", "аскорбиновая кислота", t)
    t = re.sub(r"\bорто\s*-\s*фосфат(?=\s+калия\b)", "ортофосфат", t)
    t = re.sub(r"\b([а-я]{4,}(?:ая|ой))\s+ль\b", r"\1 соль", t)           # «натриевая ль цикламовая…» -> «натриевая соль …» («со» потеряно)
    t = re.sub(r"\b([а-я]{4,})ая\s+(кислоты)\b", r"\1ой \2", t)
    t = re.sub(r"\b([а-я]{4,}ая)\s+['’]?\s*кислот\b(?!\s*[ы])", r"\1 кислота", t)
    return t


# Раскрываем только перечисления после заголовка «масла:».
_OIL = r"(?:пальмовое|подсолнечное|соевое|рапсовое|кукурузное|оливковое|льняное|кокосовое|горчичное|кунжутное|арахисовое)"
_OIL_LIST = re.compile(
    r"(^|[,;(:]\s*)(?:(?:рафинированные|дезодорированные|модифицированные|растительные)\s+)*"
    rf"масла(?:\s+растительные)?\s*:\s*({_OIL}(?:\s*,\s*{_OIL})*)(?=\s*(?:[,;).]|$))"
)


def expand_oils(text):
    return _OIL_LIST.sub(lambda m: m[1] + ", ".join(
        "масло " + kind.strip() for kind in m[2].split(",")
    ), text.strip())


def normalize(text: str, *, ocr: bool = True) -> str:
    t = roman_labels(text).lower().replace("ё", "е")
    t = re.sub(r"\b(?:масла\s+растительные|растительные\s+масла)(?:\s+(?:рафинированные|дезодорированные))*\s*,?\s+(?:в\s+т\s*\.?\s*ч\.?|в том числе)\s+гидрогенизированные\b", "растительные масла в том числе гидрогенизированные", t)
    t = re.sub(r"\bмука пшеничная в/с\b", "мука пшеничная высшего сорта", t)
    # OCR иногда вставляет название группы между буквой B и номером.
    t = re.sub(r"\bвитамины?\s+[bв]витамины\s*,?\s*(12|[12356789])\b", r"витамин b\1", t)
    if ocr:
        t = _fix_ocr_slips(_fix_scripts(strip_package_info(t)))
    t = re.sub(r"\b[eе]\s?-?(\d{3,4})([a-dавсд]?)\b", lambda m: "e" + m.group(1) + {"а": "a", "в": "b", "с": "c", "д": "d"}.get(m.group(2), m.group(2)), t)
    t = re.sub(r"(?<![a-zа-я])[вb]\s+т\s*[.,]\s*ч\s*\.?\s*(?:[вb8]\s+)?", " ", t)       # «(в т.ч. в гуаране)» → «(гуаране)»
    # начальный маркер; допускаем латинские «двойники» (COCTAB, cocтав) — OCR их путает постоянно
    m = re.search(r"(?<![а-яa-z])(?:[сc][оo0][сc][тt][аa][вb]|ингредиенты)(?: продукта)?\s*:?\s*", t)
    had_start = bool(m)
    if m:
        t = t[m.end():]
    if ocr:
        # При потере точки на этикетке отделяем описание технологии и перевод состава.
        t = re.split(r"\bпродукт\s+изготовлен\b"
                     r"|/\s*(?:[қк][ұу]рамы|куркумы|ingredients)\s*:", t, maxsplit=1)[0]
    # В «соль пищевая, вода» слово относится к ингредиенту, а не к таблице.
    m = next((x for x in _END.finditer(t) if not (
        x[0] == "пищевая" and re.search(r"\b(?:соль|сода|кислота|клетчатка|добавка|соль поваренная)\s+$", t[:x.start()])
        and re.match(r"\s*(?:[,;).]|$)", t[x.end():])
    )), None)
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
    t = expand_oils(t)
    t = t.replace(";", ",")                                      # OCR часто читает запятую как «;»
    t = t.replace("}", ")").replace("]", ")")                    # закрывающая скобка, прочитанная как } или ]
    t = _VITAMINS.sub(_group_vitamins, t)
    t = re.sub(r"\bкраситель\s*[:,]\s*(каротин[аы]?|экстракт\s+паприки)\b", r"краситель \1", t)
    t = re.sub(r"[^a-zа-я0-9\s,\-():]", " ", t)
    if ocr:
        # После «в т. ч.» OCR может оставить «: 8 гуарана». Убираем числовые
        # обрывки до разбора скобок, сохраняя B6, E211 и 3-замещенный.
        t = re.sub(r"(^|[,(:])\s*\d+(?:\s+\d+)*(?=\s*(?:[,)]|$)|\s+(?!замещ)[а-яa-z])", r"\1 ", t)
    else:
        t = re.sub(r"(^|[,(])\s*\d\s+(?=[а-я])", r"\1 ", t)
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
