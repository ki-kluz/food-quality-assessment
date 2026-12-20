import re
import httpx
from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

def valid_explanation(text, score):
    """Отсекаем пустой ответ, превышение лимита и явные расхождения балла."""
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        return False
    values = re.findall(r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(?:/|из)\s*100\b", text, re.I)
    values += re.findall(r'(?:оценка|итог|score)["\s:—=-]*(\d+(?:[.,]\d+)?)', text, re.I)
    return all(float(v.replace(",", ".")) == score for v in values)


async def explain(p: dict) -> str:
    """LLM получает уже рассчитанный балл и факты; балл не меняет (NFR-011)."""
    if not LLM_API_KEY:
        raise RuntimeError("no key")
    facts = (f"Состав: {', '.join(p['ingredients'])}\nОценка: {p['score']}/100\n"
             f"Категории: " + "; ".join(f"{i['name']} — {i['category']}" for i in p['positives'] + p['negatives']) +
             "\nТоп штрафов: " + ", ".join(i['name'] for i in p['negatives']))
    # max_completion_tokens с запасом: у reasoning-моделей в лимит входят и «мысли», при 900 JSON мог обрезаться
    body = {"model": LLM_MODEL, "temperature": 0.2, "max_completion_tokens": 2500, "response_format": {"type": "json_object"}, "messages": [
        {"role": "system", "content": "Ты объясняешь оценку состава продукта по-русски. "
         "Верни ТОЛЬКО JSON без пояснений: {\"positives\":[{\"name\":\"\",\"text\":\"\"}],\"negatives\":[{\"name\":\"\",\"text\":\"\"}]} — "
         "text: «как может влиять», до 100 символов. Весь JSON до 1000 символов. Не указывай балл, не давай медицинских рекомендаций, "
         "не называй продукт безопасным или опасным."},
        {"role": "user", "content": facts}]}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(f"{LLM_BASE_URL}/chat/completions", json=body,
                         headers={"Authorization": f"Bearer {LLM_API_KEY}"})
        if r.status_code >= 400:
            raise RuntimeError(f"llm {r.status_code}: {r.text[:300]}")
    text = (r.json()["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise RuntimeError("empty")
    return text


CLEAN_SYSTEM = (
    "Ты чистишь сырой текст OCR с этикетки продукта. На входе один или несколько вариантов распознавания одной и той же "
    "этикетки (в них опечатки, перепутанные буквы, обрывки слов, лишние символы, реклама, пищевая ценность, адреса, сроки). "
    "Твоя задача: вернуть ТОЛЬКО перечень ингредиентов (состав) на русском, через запятую, в исходном порядке.\n"
    "Правила:\n"
    "1) Исправляй очевидные ошибки OCR («КОЗЕИН» -> «кофеин», латиница вместо кириллицы, склеенные/разорванные слова, потерянные скобки).\n"
    "2) Если один и тот же ингредиент есть в нескольких вариантах, бери самое осмысленное написание и не дублируй.\n"
    "3) Сохраняй вложенность в скобках («краситель (кармины, E150d)»), E-номера пиши как E211.\n"
    "4) УДАЛЯЙ всё, что не состав: название и слоган, пищевую и энергетическую ценность, массу/объём, сроки и условия хранения, "
    "изготовителя, адреса, штрихкоды, ГОСТ/ТУ, предупреждения и противопоказания.\n"
    "5) НИЧЕГО НЕ ВЫДУМЫВАЙ. Не добавляй ингредиенты, которых нет в тексте даже в искажённом виде. Если слово совсем нечитаемо "
    "и угадать его нельзя, пропусти его.\n"
    "6) Если состава в тексте нет или он не читается, верни пустую строку в composition.\n"
    "Верни ТОЛЬКО JSON: {\"composition\": \"...\"} без пояснений."
)


def _json_obj(t: str):
    import json
    t = t.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        return json.loads(m.group(0)) if m else None


async def clean_composition(raws: list[str]) -> str:
    """Приводит сырой OCR-текст в нормальный перечень состава. Ничего не оценивает и баллы не трогает.
    -> строка состава (может быть пустой, если LLM не нашла состав)."""
    if not LLM_API_KEY:
        raise RuntimeError("no key")
    parts = [f"Вариант {i}:\n{r.strip()[:4000]}" for i, r in enumerate(raws, 1) if r and r.strip()]
    if not parts:
        return ""
    body = {"model": LLM_MODEL, "temperature": 0, "max_completion_tokens": 2500,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": CLEAN_SYSTEM},
                         {"role": "user", "content": "\n\n".join(parts)}]}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(f"{LLM_BASE_URL}/chat/completions", json=body,
                         headers={"Authorization": f"Bearer {LLM_API_KEY}"})
        if r.status_code >= 400:
            raise RuntimeError(f"llm {r.status_code}: {r.text[:300]}")
    obj = _json_obj((r.json()["choices"][0]["message"].get("content") or ""))
    out = str((obj or {}).get("composition") or "").strip()
    return out[:5000]