"""Запуск тестов именно из текущей копии репозитория. Python 3.11, macOS/Linux."""

import argparse
import getpass
import hashlib
import os
import shutil
import subprocess as sp
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
CACHE = Path(os.getenv("FOODQA_LAB", SOURCE.parent / "04_Lab/.foodqa-lab4"))
LOCAL = (CACHE / "base/pytest").is_dir() and not os.getenv("FOODQA_VENV")
PG = Path(
    os.getenv("PG_BIN", CACHE / "pg18/bin" if LOCAL else Path(shutil.which("initdb") or "/bin").parent)
)
PY = "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11" if LOCAL else sys.executable
DB = "lab_evidence"
DUMP = CACHE / "catalog.dump"
OUT = HERE / "results"


def environment():
    paths = [SOURCE / "backend", HERE]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PG", "PYTHON", "PYTEST"))}
    if LOCAL:
        paths.extend([HERE / ".deps", *(CACHE / d for d in ("pkgs", "ml", "deps", "base"))])
        env.update(
            HF_HOME=str(CACHE / "hf"), HF_HUB_OFFLINE="1", EASYOCR_MODULE_PATH=str(CACHE / "easy")
        )
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, paths)),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
        TOKENIZERS_PARALLELISM="false",
        OMP_NUM_THREADS="2",
        MPLCONFIGDIR=str(OUT / "mpl"),
        OCR_TESSERACT="0",
        DEV_MODE="true",
        ADMIN_IDS="42",
        BOT_TOKEN="000:test-only",
        LLM_API_KEY="",
        LLM_CLEAN="false",
        DATABASE_URL="",
        UNRATED_SHARE="0.5",
        FUZZY_LEX_MIN="80",
        COVERAGE_FILE=str(OUT / ".coverage"),
    )
    return env


def python(env, *args, check=False):
    return sp.run(
        [PY, *(["-S"] if LOCAL else []), "-u", *args], cwd=SOURCE, env=env, check=check
    ).returncode


def local_catalog():
    """Снимок справочника до запуска тестов, общий для одинаковых входных данных."""
    cache_dir = os.getenv("FOODQA_CATALOG_CACHE")
    if not cache_dir and not LOCAL:
        return None
    files = [
        "db/schema.sql",
        "db/profile_links.sql",
        "backend/app/schema.py",
        "db/ingredients.js",
        "backend/app/seed.py",
        "backend/app/catalog.py",
        "backend/app/embed.py",
        "backend/app/config.py",
        "backend/requirements.txt",
        "tests/requirements.txt",
    ]
    if (
        not cache_dir and DUMP.is_file()
        and all(
            (CACHE / "source" / f).is_file()
            and (SOURCE / f).read_bytes() == (CACHE / "source" / f).read_bytes()
            for f in files
        )
    ):
        return DUMP
    digest = hashlib.sha256(sp.check_output([PG / "pg_dump", "--version"]))
    for name in files:
        digest.update(hashlib.sha256((SOURCE / name).read_bytes()).digest())
    directory = Path(cache_dir) if cache_dir else HERE / ".deps"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"catalog-{digest.hexdigest()}.dump"


@contextmanager
def database(env, legacy=False):
    # Новый кластер без TCP, только приватный Unix-сокет в каталоге владельца.
    root = Path(tempfile.mkdtemp(prefix="fqa-", dir="/tmp")).resolve()
    data = root / "data"
    log = root / "server.log"
    env.update(
        PGHOST=str(root),
        PGPORT="54187",
        PGUSER=getpass.getuser(),
        PGDATABASE=DB,
        DATABASE_URL=f"postgresql:///{DB}?host={root}&port=54187",
    )

    def pg(tool, *args):
        sp.run([PG / tool, *args], cwd=root, env=env, check=True, stdout=sp.DEVNULL)

    print("Подготовка временной PostgreSQL с pgvector…", flush=True)
    try:
        pg("initdb", "-D", data, "-E", "UTF8", "--locale=C", "-A", "trust", "--no-sync")
        pg(
            "pg_ctl",
            "-D",
            data,
            "-l",
            log,
            "-o",
            f"-k {root} -p 54187 -c listen_addresses='' -c shared_buffers=32MB",
            "-w",
            "start",
        )
        pg("createdb", DB)
        snapshot = None if legacy else local_catalog()
        restored = False
        if snapshot and snapshot.is_file():
            print("Восстановление справочника и векторов из снимка…", flush=True)
            try:
                pg("pg_restore", "--exit-on-error", "--no-owner", "-d", DB, snapshot)
                restored = True
            except sp.CalledProcessError:
                print("Не удалось восстановить снимок. Создаём чистую базу заново.", flush=True)
                pg("dropdb", DB)
                pg("createdb", DB)
        if not legacy and not restored:
            print("Первичное заполнение справочника. Дождитесь окончания.", flush=True)
            python(env, "-m", "app.seed", check=True)
            if snapshot and snapshot.parent.is_dir() and snapshot == local_catalog():
                # Save before the first test or manual request, then publish atomically.
                with tempfile.TemporaryDirectory(dir=snapshot.parent) as folder:
                    tmp = Path(folder) / "seed.dump"
                    pg("pg_dump", "-Fc", "-f", tmp, DB)
                    tmp.replace(snapshot)
                print("Чистый снимок справочника сохранён.", flush=True)
        env.update(FOODQA_TEMP_DB=str(root), FOODQA_PG_BIN=str(PG))
        yield
    except sp.CalledProcessError:
        if log.exists():
            print(log.read_text()[-1100:], file=sys.stderr)
        raise
    finally:
        if (data / "postmaster.pid").exists():
            pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")
        shutil.rmtree(root)
        print("Временная база остановлена и удалена.", flush=True)


def main():
    modes = ["unit", "api", "formula", "ui", "system", "all", "manual", "ocr", "list", "legacy"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=modes, default="unit", nargs="?")
    parser.add_argument("-k", help="Фильтр выражением pytest")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("-v", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    env = environment()
    mode = args.mode
    print(f"FoodQA · {mode} · {SOURCE}", flush=True)
    if mode == "ocr":
        return python(env, "-m", "app.selftest", "tests/data/label.png")
    db = mode not in {"unit", "list"}
    with database(env, mode == "legacy") if db else nullcontext():
        if mode == "legacy":
            from legacy.replay import replay

            return replay(env, python, OUT)
        if mode == "manual":
            return python(env, "tests/manual.py", str(args.port))
        target = {"all": "tests", "list": "tests", "formula": "tests/api/test_flow.py"}.get(
            mode, "tests/" + mode
        )
        opts = ["-v" if args.v else "-q", "--tb=short", "-p", "no:cacheprovider", target]
        if mode == "list":
            opts += ["--collect-only"]
        else:
            opts += ["--junitxml", str(OUT / f"{mode}.xml")]
        if mode == "formula":
            opts += ["-s", "-k", "test_formula"]
        elif args.k:
            opts += ["-k", args.k]
        env["FOODQA_REPORT"] = str(OUT / f"{mode}.csv")
        cov = args.coverage and mode != "list"
        prefix = ["-m", "coverage", "run", "--source=backend/app"] if cov else []
        result = python(env, *prefix, "-m", "pytest", *opts)
        if cov:
            python(env, "-m", "coverage", "report", check=True)
            python(env, "-m", "coverage", "html", "-d", str(OUT / "html"), check=True)
        if result in (0, 1):
            from traceability import build

            build(Path(env["FOODQA_REPORT"]))
        return result


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, sp.CalledProcessError) as exc:
        sys.exit(f"Ошибка подготовки или запуска стенда. {exc}")
