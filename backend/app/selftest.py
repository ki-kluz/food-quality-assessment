"""Проверки без БД и Telegram:
    python -m app.selftest photo.jpg   — прочитает состав EasyOCR'ом и покажет, как его разберёт пайплайн
    python -m app.selftest             — проверит только ключ LLM-провайдера (нужен для «Подробности от ИИ»)
"""
import json, logging, pathlib, sys, httpx
from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, INGREDIENTS_JS
from . import pipeline as P, matcher

logging.basicConfig(level=logging.INFO, format="%(message)s")

if len(sys.argv) > 1:
    from .ocr import run_ocr
    text, conf = run_ocr(open(sys.argv[1], "rb").read())
    print("\n--- OCR ---\n", text or "(пусто)", f"\nуверенность={conf:.2f}")
    t = INGREDIENTS_JS.read_text(encoding="utf-8")
    recs = json.loads(t[t.index("["): t.rindex("]") + 1])
    idx = matcher.Index([(a, i) for i, r in enumerate(recs) for a in [r["n"]] + r["a"]])
    print("\n--- РАЗБОР (так же, как на бэкенде) ---")
    known = 0
    items = idx.refine(P.extract(P.normalize(text)))
    for n, par in items:
        h = idx.find(n)
        known += bool(h)
        print("  ", "✓ " + recs[h[0]]["n"] if h else "✗ неизвестно", " <-", n)
    print(f"распознано {known} из {len(items)}")
if not LLM_API_KEY:
    print("\nLLM: ключ пуст (нужен только для «Подробности от ИИ»)")
else:
    r = httpx.get(f"{LLM_BASE_URL}/models", headers={"Authorization": f"Bearer {LLM_API_KEY}"}, timeout=15)
    print(f"\nLLM ({LLM_BASE_URL}, модель {LLM_MODEL}):", "ключ OK" if r.status_code == 200 else f"ОШИБКА {r.status_code} {r.text[:200]}")
