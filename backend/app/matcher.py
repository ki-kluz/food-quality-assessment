"""Сопоставление названий ингредиентов со справочником без нейросети: точное совпадение →
совпадение по основам слов (кисломолочные/кисломолочный, жиры/жир) → вхождение синонима в название.
Алгоритм зеркален frontend/js/app.js (демо-режим) — менять синхронно."""
import re
from dataclasses import dataclass

from rapidfuzz import fuzz
from .pipeline import VITAMIN_GROUP


@dataclass(frozen=True)
class CompositionQuality:
    known: int
    total: int
    unique: int
    exact: int
    missing: int = 0

    @classmethod
    def measure(cls, index, names, raws=()):
        hits = [h for name in names if (h := index.find(name))]
        found = {h[0] for h in hits}
        # После скобки OCR иногда теряет запятую. Учитываем только целые словарные
        # названия, которые были в исходном тексте и пропали при разборе.
        missing = set()
        for raw in raws:
            for tail in re.findall(r"[)\]}]['’]?\s+([^,;:().!?\n]+)", raw):
                entry = index.exact.get(norm(tail))
                if entry and entry[0] not in found:
                    missing.add(entry[0])
        return cls(len(hits), len(names), len(found),
                   len({h[0] for h in hits if h[2] == 1.0}), len(missing))

    @property
    def coverage(self):
        return self.known / max(1, self.total + self.missing)

    def improves_on(self, original):
        """Повторы не дают выигрыша. Точные совпадения служат признаком исправления опечаток."""
        if self.total < 2 or not self.known or self.known < original.known:
            return False
        gain = self.unique - original.unique
        extra_unknown = (self.total - self.known) - (original.total - original.known)
        if gain > 0:
            # Допускаем небольшое падение доли, если новых известных больше, чем нового шума.
            return gain > extra_unknown
        return gain == 0 and (extra_unknown < 0 or
                              (extra_unknown == 0 and self.exact > original.exact))

# Не отбрасываем существительные на -ий (натрий, магний) и -ой (настой).
_ADJECTIVE = re.compile(r"(?!(?:магний|кремний|алюминий|настой|мороженое|сурими)$)[а-я-]{3,}(?:ый|ский|ний|чий|ной|вой|той|ая|яя|ое|ее|ые|ие|ых|их|ого|его|ыми|ими)")

_SUF = sorted("ыми ими ого его ому ему ами ями ов ев ей ой ий ый ая яя ое ее ые ие ых их ую юю ом ем ах ях ам ям а я у ю е о ы и ь й".split(),
              key=len, reverse=True)
_NOISE = {"замещенн", "замещен", "однозамещенн", "трехзамещенн"}
_STOP = {"из", "и", "с", "со", "на", "в", "для", "по", "типа", "тип", "вид"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("ё", "е")).strip()


def stem(w: str) -> str:
    for s in _SUF:
        if w.endswith(s) and len(w) - len(s) >= 3:
            return w[:-len(s)]
    return w


def _isE(x: str) -> bool:
    return re.fullmatch(r"e\d{3,4}[a-d]?", x) is not None


def toks(s: str) -> frozenset:
    return frozenset(stem(t) for t in re.split(r"[\s\-/]+", norm(s)) if t and t not in _STOP)


class Index:
    def __init__(self, rows):
        """rows: [(alias_text, ingredient_id)]"""
        self.exact, self.eq, self.al = {}, {}, []
        for alias, iid in rows:
            n = norm(alias)
            self.exact.setdefault(n, (iid, alias))
            t = toks(n)
            if t:
                self.eq.setdefault(t, (iid, alias))
                self.al.append((t, iid, alias))
        # Расширяем точный индекс, в том числе для уже заполненных баз.
        for i, code in enumerate(("i","ii","iii","iv","v","vi","vii","viii")):
            groups = [("пирофосфат","e450"), ("пирофосфаты","e450"), ("e450","e450")]
            if i < 4:
                groups.extend((prefix+"колер", "e150"+"abcd"[i])
                              for prefix in ("", "сахарный ", "краситель сахарный ", "краситель "))
            if i < 2:
                groups.extend((flour,"мука пшеничная") for flour in
                              ("мука", "мука пшеничная", "мука хлебопекарная", "мука пшеничная хлебопекарная"))
            for head, key in groups:
                if key in self.exact:
                    alias = head+" "+code+(" сорта" if head.startswith("мука") else "")
                    self.exact[alias] = (self.exact[key][0], alias)
        if "гидрогенизированные масла" in self.exact:
            self.exact["растительные масла в том числе гидрогенизированные"] = self.exact["гидрогенизированные масла"]
        self.max_words = max((len(k.split()) for k in self.exact), default=1)
        self.phrase_starts = {" ".join(parts[:n]) for key in self.exact
                              for parts in [key.split()] for n in range(2, len(parts))}
        self._vocab_set = {w for k in self.exact for w in re.split(r"[\s\-/]+", k)
                           if re.fullmatch(r"[а-я]+", w)}

    def _ingredient_starts(self, words, start):
        """Сначала всё название, затем без вводных прилагательных, как в app.js."""
        yield start
        for i in range(start, min(start + 3, len(words) - 1)):
            if words[i] in self.exact or not re.fullmatch(r"[а-я-]{2,}(?:ый|ий|ой|ая|яя|ое|ее|ые|ие)", words[i]):
                break
            yield i + 1

    def _ingredient_end(self, words, start):
        for head in self._ingredient_starts(words, start):
            for end in range(min(len(words), head + self.max_words), head, -1):
                phrase = " ".join(words[head:end])
                if phrase in self.exact or phrase in self.phrase_starts:
                    if (end < len(words) and _isE(words[end]) and words[end] in self.exact
                            and phrase in self.exact and self.exact[phrase][0] == self.exact[words[end]][0]):
                        return end + 1
                    if end < len(words) and words[end] in {"из", "с", "со", "без"}:
                        j = end + 1
                        while j + 1 < len(words) and words[j].endswith(
                            ("ой", "ей", "ых", "их", "ого", "его", "ым", "им", "ыми", "ими")
                        ):
                            j += 1
                        return min(j + 1, len(words))
                    return end
        return start

    def find(self, name: str):
        """-> (ingredient_id, alias, similarity) | None"""
        n = norm(name)
        if n in self.exact:
            return (*self.exact[n], 1.0)
        if VITAMIN_GROUP.fullmatch(n) and "витамины" in self.exact:
            return (*self.exact["витамины"], 0.9)
        if n == "натриевая соль":
            return None  # Неизвестно, о какой соли идёт речь.
        head = re.split(r" (?:из|с|со|без) ", n, maxsplit=1)[0]
        if head != n and head in self.exact:
            return (*self.exact[head], 0.9)
        t = toks(n)
        if not t:
            return None
        if t in self.eq:
            return (*self.eq[t], 0.98)
        # «Цитрусовый сок» относится к соку, даже если в базе раньше встретились цитрусовые.
        words = n.split()
        for head in self._ingredient_starts(words, 0):
            if not head:
                continue
            base = " ".join(words[head:])
            if base == "натриевая соль":
                return None
            if base in self.exact:
                return (*self.exact[base], 0.9)
        best = None
        for at, iid, alias in self.al:
            if at <= t and (len(at) >= 2 or len(at) / len(t) >= 0.5 or _isE(next(iter(at)))):
                key = (len(at), any(_isE(x) for x in at), -len(t - at))
                if best is None or key > best[0]:
                    best = (key, iid, alias)
        return (best[1], best[2], 0.9) if best else None


    # ───────── разбиение слипшихся имён и отсечение «прозы» (для текста, прочитанного OCR) ─────────
    def _words(self, name: str):
        return [t for t in re.split(r"[\s\-/]+", norm(name)) if t and t not in _STOP]

    def _exact_parts(self, name):
        """Разделяем по пробелам только при полном покрытии точными названиями."""
        words = norm(name).split()
        n = len(words)
        if n < 2:
            return None
        ends = {n: n}
        for i in range(n - 1, -1, -1):
            for j in range(min(n, i + self.max_words), i, -1):
                if j in ends and " ".join(words[i:j]) in self.exact:
                    ends[i] = j
                    break
        if 0 not in ends:
            return None
        parts, i = [], 0
        while i < n:
            parts.append((" ".join(words[i:ends[i]]), True))
            i = ends[i]
        return parts

    def segment(self, name: str):
        """Режет строку без запятых на куски по словарю (самое длинное совпадение слева направо).
        -> [(текст, известен_ли)]"""
        ws = self._words(name)
        st = [stem(w) for w in ws]
        out, unk, i = [], [], 0

        def flush():
            if unk:
                out.append((" ".join(unk), False)); unk.clear()
        while i < len(ws):
            if out and out[-1][1] and not unk and (ws[i].isdigit() or st[i] in _NOISE):
                i += 1; continue                                   # «…натрия 3 замещенный» — уточнение, не ингредиент
            hit = None
            for L in range(min(5, len(ws) - i), 0, -1):
                key = frozenset(st[i:i + L])
                if len(key) == L and key in self.eq and (L > 1 or len(ws[i]) >= 4):
                    hit = L; break
            if hit:
                flush(); out.append((" ".join(ws[i:i + hit]), True)); i += hit
            else:
                unk.append(ws[i]); i += 1
        flush()
        return out

    def _manual_parts(self, name):
        """Берём длинные названия первыми, соседние неизвестные слова оставляем вместе."""
        words = norm(name).split()
        parts = []
        i = 0
        while i < len(words):
            end = self._ingredient_end(words, i)
            if end > i:
                parts.append((" ".join(words[i:end]), True))
                i = end
            else:
                if parts and not parts[-1][1]:
                    parts[-1] = (parts[-1][0] + " " + words[i], False)
                else:
                    parts.append((words[i], False))
                i += 1
        return parts

    def refine_manual(self, flat, *, structured=False):
        """При ручном вводе исправляем только лишние повторы последней буквы."""
        repaired = [(self._repair(n, repeats_only=True) or n, parent) for n, parent in flat]
        items = self._refine(repaired, manual=True, structured=structured)
        if not structured:
            items = self._stitch(items, manual=True)
        return self._drop_noise(self._drop_header(items))

    def refine(self, flat):
        """См. _refine; затем убираем «заголовок» продукта перед составом и одиночные буквы-шум (на любом выходе)."""
        flat = [(self._repair(n) or n if not n.startswith("\x00") else n, par) for n, par in flat]     # опечатки чиним ДО разбиения на куски
        return self._drop_noise(self._drop_header(self._stitch(self._repair_unknown(self._refine(flat)))))

    def _refine(self, flat, *, manual=False, structured=False):
        """[(имя, индекс родителя)] -> то же, но (1) длинные слипшиеся имена разбиты по словарю,
        (2) хвост из прозы (длинный неизвестный кусок после нескольких известных ингредиентов) отсечён."""
        out, remap, known = [], {}, 0
        for old_i, (name, parent) in enumerate(flat):
            if name.startswith("\x00"):                           # одиночное содержимое скобок: берём только известное
                name = name[1:]
                if manual and name.startswith("тип "):
                    continue
                hit = self.find(name)
                par_hit = self.find(flat[parent][0].lstrip("\x00")) if parent is not None else None
                # Уточнение «пектины (цитрусовый)» не должно совпадать по основе с «цитрусовые».
                if manual and par_hit and name not in self.exact and re.fullmatch(
                    r"[а-яё-]+(?:ый|ий|ой|ая|яя|ое|ее|ые|ие)", name
                ):
                    continue
                if not hit or (par_hit and par_hit[0] == hit[0]):     # неизвестное или тот же ингредиент, что и снаружи
                    continue
            ws = self._words(name)
            if structured or VITAMIN_GROUP.fullmatch(name) or (not manual and re.search(r" (?:из|с|со|без) ", name)
                              and self._ingredient_end(name.split(), 0) == len(name.split())):
                pieces = [(name, bool(self.find(name)))]
            else:
                pieces = self._manual_parts(name) if manual else self._exact_parts(name)
            if pieces is None and len(ws) >= 4:
                hit = self.find(name)
                cover = 0.0
                if hit:
                    cover = len(toks(hit[1])) / max(1, len(toks(name)))
                if not hit or cover < 1.0:
                    seg = self.segment(name)
                    prose = any(not k and len(self._words(t)) >= 5 for t, k in seg)      # длинный неизвестный кусок = проза
                    if len(seg) >= 2 and (sum(1 for _, k in seg if k) >= 2 or not hit or prose):
                        pieces = seg
            if pieces is None and len(ws) >= 2:
                hit = self.find(name)
                if not hit or len(toks(hit[1])) < len(toks(name)):    # слипшиеся «говядина крахмал» (OCR потерял запятую)
                    seg = self.segment(name)
                    if len(seg) >= 2 and all(k for _, k in seg):      # режем, только если ВСЕ куски известны
                        pieces = seg
            if pieces is None:
                pieces = [(name, bool(self.find(name)))]
            first = True
            for text, ok in pieces:
                if not manual and not ok and len(self._words(text)) >= 5 and known >= 3:
                    return out                                    # дальше идёт проза (предупреждения, пищевая ценность)
                if ok:
                    known += 1
                if first:
                    remap[old_i] = len(out)
                    first = False
                out.append((text, remap.get(parent) if parent is not None else None))
        return out

    def merge(self, lists):
        """Объединяет результаты нескольких OCR-движков. Основа — список, где больше известных ингредиентов.
        Из остальных берём только ИЗВЕСТНЫЕ словарю ингредиенты, которых в основе ещё нет (неизвестный мусор не тащим).
        Если в основе есть непонятное слово, похожее на добавляемое («лимонная кмсiотм» ~ «лимонная кислота»), заменяем его
        на месте, иначе добавляем в конец. Возвращает плоский список названий."""
        lists = [l for l in lists if l]
        if not lists:
            return []
        lists = sorted(lists, key=lambda l: -sum(1 for n, _ in l if self.find(n)))      # sorted стабилен: при равенстве порядок движков
        names = [n for n, _ in lists[0]]
        have = {h[0] for h in (self.find(n) for n in names) if h}
        for other in lists[1:]:
            for n, _p in other:
                h = self.find(n)
                if not h or h[0] in have or re.search(r"\b\d{1,2}\b", n):     # строки с «86» и т.п. — шум второго движка
                    continue
                have.add(h[0])
                best, pos = 0.0, -1
                for i, b in enumerate(names):
                    if self.find(b):
                        continue
                    r = fuzz.ratio(b, n)
                    if r > best:
                        best, pos = r, i
                if best >= 60:
                    names[pos] = n
                else:
                    names.append(n)
        return names

    def _repair_unknown(self, items):
        """Неизвестный элемент с опечаткой OCR («цирать натрия» вместо «цитрат натрия») чиним по словарю и оставляем,
        только если после починки он опознался. Известные элементы не трогаем."""
        out = []
        for n, par in items:
            if not self.find(n):
                fixed = self._repair(n)
                if fixed and self.find(fixed):
                    n = fixed
            out.append((n, par))
        return out

    def _repair(self, name, *, repeats_only=False):
        words, changed = norm(name).split(" "), False
        for i, w in enumerate(words):
            if w in self._vocab_set or not re.fullmatch(r"[а-я]+", w):
                continue
            fixed = w
            while len(fixed) > 1 and fixed[-1] == fixed[-2]:
                fixed = fixed[:-1]
                if fixed in self._vocab_set:
                    words[i], changed = fixed, True
                    break
            if repeats_only or words[i] != w or len(w) < 5:
                continue
            # Для OCR допускаем только одну однозначную перестановку соседних букв.
            if len(w) > 40:
                continue
            candidates = set()
            for j in range(len(w) - 1):
                candidate = w[:j] + w[j + 1] + w[j] + w[j + 2:]
                if candidate in self._vocab_set:
                    candidates.add(candidate)
            if len(candidates) == 1:
                words[i], changed = candidates.pop(), True
        return " ".join(words) if changed else None

    def _stitch(self, items, manual=False):
        """OCR рвёт перечень на обрывки: «эфиры глицерина и смоляных / кислот)» превращается в «эфиры глицерина»,
        «смоляных» и «кислот», причём порядок строк иногда путается. Чиним в два шага:
        1) осиротевшее «кислот» приставляем к неизвестному прилагательному («смоляных»), если такое ровно одно;
        2) соседние обрывки склеиваем, если склейка — точный синоним справочника (и хотя бы один обрывок был неизвестен)."""
        items = list(items)
        # шаг 1
        orphans = [i for i, (n, _p) in enumerate(items) if norm(n) in _ORPHAN and not self.find(n)]
        adjs = [i for i, (n, _p) in enumerate(items) if re.fullmatch(r"[а-я]{4,}(?:ых|их)", norm(n)) and not self.find(n)]
        if not manual and len(orphans) == 1 and len(adjs) == 1:
            o, a = orphans[0], adjs[0]
            items[a] = (f"{items[a][0]} {items[o][0]}", items[a][1])
            items = self._without(items, {o})
        # шаг 2
        i = 0
        while i < len(items):
            for size in (4, 3, 2):
                win = items[i:i + size]
                if len(win) < size or len({p for _n, p in win}) != 1:
                    continue
                idxs = set(range(i, i + size))
                if any(p in idxs for _n, p in items):                          # у обрывков есть вложенные элементы — не трогаем
                    continue
                cand = " ".join(n for n, _p in win)
                if manual or all(self.find(n) for n, _p in win):
                    if norm(cand) not in self.exact or not any(_ADJECTIVE.fullmatch(norm(n)) for n, _ in win):
                        continue
                hit = self.find(cand)
                # склейка должна добавлять смысл: «лимонная кислота» + «кислот» дали бы тот же набор основ — это просто повтор
                if hit and hit[2] >= 0.98 and all(toks(cand) != toks(n) for n, _p in win):
                    items[i] = (cand, win[0][1])
                    items = self._without(items, set(range(i + 1, i + size)))
                    break
            i += 1
        return items

    @staticmethod
    def _without(items, drop):
        """Удаляет элементы по индексам и пересчитывает ссылки на родителей."""
        remap, out = {}, []
        for i, (n, par) in enumerate(items):
            if i in drop:
                continue
            remap[i] = len(out)
            out.append((n, par))
        return [(n, remap.get(par) if par is not None else None) for n, par in out]

    def _drop_noise(self, items):
        """После склейки удаляем короткий шум и оставшиеся одиночные определения."""
        parents = {p for _, p in items if p is not None}
        keep = [(bool(self.find(n)) or len(n.replace(" ", "")) > 2)
                and (i in parents or norm(n) in self.exact or not _ADJECTIVE.fullmatch(norm(n)))
                for i, (n, _) in enumerate(items)]
        if all(keep):
            return items
        remap, out = {}, []
        for i, (n, par) in enumerate(items):
            if keep[i]:
                remap[i] = len(out)
                out.append((n, remap.get(par) if par is not None else None))
        return out

    def _drop_header(self, items):
        """Если до первого известного ингредиента идёт длинный набор неизвестных слов — это название продукта или
        рекламная строка («напиток безалкогольный тонизирующий …»), а не состав: отбрасываем. Короткий неизвестный
        первый ингредиент (до 6 слов) оставляем."""
        first = next((i for i, (n, _p) in enumerate(items) if self.find(n)), None)
        if not first:
            return items
        lead = items[:first]
        if sum(len(self._words(n)) for n, _p in lead) < 7:
            return items
        remap, out = {}, []
        for i, (n, par) in enumerate(items):
            if i < first:
                continue
            remap[i] = len(out)
            out.append((n, remap.get(par) if par is not None else None))
        return out


_ORPHAN = {"кислот", "кислоты"}
_VOW = set("аеёиоуыэюя")
_ROWS = ("йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю")


def looks_like_gibberish(name: str) -> bool:
    """Набор букв, который не может быть названием ингредиента: «лоллолло», «хахахаха», «ццкрпл», «аааа».
    Эвристика только по русским словам; латиницу, цифры и E-коды не трогаем."""
    words = [w for w in re.split(r"[\s\-/,()]+", norm(name)) if w]
    ru = [w for w in words if re.fullmatch(r"[а-я]+", w)]
    if not ru:
        return False

    def bad(w: str) -> bool:
        if len(w) < 4:
            return False
        if not set(w) & _VOW:
            return True
        if re.search(r"(.)\1\1", w):
            return True
        if re.search(r"[бвгджзклмнпрстфхцчшщ]{5,}", w):
            return True
        if any(w[i:i + 5] in row for row in _ROWS for i in range(len(w) - 4)):      # «ывапрол», «йцукен»: ряд клавиатуры
            return True
        for u in (2, 3, 4):                                   # повтор одного слога: «лоллолло», «хахахаха»
            if len(w) >= max(6, 2 * u + 1) and w == (w[:u] * (len(w) // u + 1))[:len(w)]:
                return True
        return False
    return sum(map(bad, ru)) * 2 >= len(ru)


_IDX = None


async def get_index(conn) -> Index:
    global _IDX
    if _IDX is None:
        rows = await conn.fetch("SELECT alias_text, ingredient_id FROM ingredient_alias")
        _IDX = Index([(r["alias_text"], r["ingredient_id"]) for r in rows])
    return _IDX


def reset():
    """Вызывать после изменения справочника."""
    global _IDX
    _IDX = None
