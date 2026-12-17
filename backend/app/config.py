import os, pathlib

# Пути. В Docker код лежит в /srv (app/, schema.sql, static/), в репозитории — backend/ и рядом frontend/.
BASE = pathlib.Path(__file__).resolve().parent.parent
STATIC_DIR = next((p for p in (BASE / "static", BASE.parent / "frontend") if p.is_dir()), BASE / "static")
DB_DIR = next((p for p in (BASE / "db", BASE.parent / "db") if p.is_dir()), BASE / "db")
SCHEMA_FILE = DB_DIR / "schema.sql"             # структура таблиц
INGREDIENTS_JS = DB_DIR / "ingredients.js"      # содержимое справочника ингредиентов
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
WEBAPP_URL = os.environ.get("WEBAPP_URL", "")
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://foodqa:foodqa@localhost:5432/foodqa")
# Любой OpenAI-совместимый провайдер (Groq, xAI, Mistral...): меняется тремя строками в .env
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")              # только «Подробности от ИИ»
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
DEV_MODE = os.environ.get("DEV_MODE", "false").lower() == "true"
SIM_THRESHOLD = 0.85          # FR-052
MAX_IMAGE = 10 * 1024 * 1024  # FR-008
# Автоочистка OCR через LLM: включается, только когда распознанный состав «плохой» (доля известных ингредиентов ниже порога)
LLM_CLEAN = os.environ.get("LLM_CLEAN", "true").lower() == "true"
LLM_CLEAN_BELOW = float(os.environ.get("LLM_CLEAN_BELOW", "0.6"))
UNRATED_SHARE = float(os.environ.get("UNRATED_SHARE", "0.5"))      # доля неизвестных ингредиентов, начиная с которой оценку не ставим
FUZZY_LEX_MIN = int(os.environ.get("FUZZY_LEX_MIN", "80"))      # совпадение «по смыслу» принимаем, только если слова ещё и похожи по буквам (0–100)