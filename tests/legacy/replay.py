"""Воспроизвести тесты родителя PR 13 только с соответствующей версией приложения."""

import os
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

BASE = "d0d46fea631a57380e43596782f486cff8359a23"


def replay(env, python, output):
    git = ["git", "-C", str(Path(__file__).resolve().parents[2])]
    print("Архивная архитектура", BASE, flush=True)
    with tempfile.TemporaryDirectory(prefix="foodqa-old-") as temp:
        target = Path(temp)
        paths = sp.check_output(
            git
            + [
                "ls-tree",
                "-r",
                "--name-only",
                BASE,
                "--",
                "backend/src",
                "database/migrations",
                "docs/fixtures",
                "frontend",
            ],
            text=True,
        )
        for path in paths.splitlines():
            dest = target / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(sp.check_output(git + ["show", BASE + ":" + path]))
        for folder in ("api", "domain"):
            shutil.copytree(Path(__file__).parent / folder, target / "backend/tests" / folder)
        url = env["DATABASE_URL"]
        env.update(
            FOODQA_TEST_DATABASE_URL=url,
            FOODQA_DATABASE_URL=url,
            PYTHONPATH=str(target / "backend/src") + os.pathsep + env["PYTHONPATH"],
        )
        env.pop("FOODQA_BOT_TOKEN", None)
        env.pop("FOODQA_AUTH_MODE", None)
        for migration in sorted((target / "database/migrations").glob("*.sql")):
            sp.run(
                [Path(env["FOODQA_PG_BIN"]) / "psql", "-X", "-v", "ON_ERROR_STOP=1", "-f", migration],
                env=env,
                check=True,
                stdout=sp.DEVNULL,
            )
        python(env, "-m", "foodqa.infrastructure.seed", check=True)
        return python(
            env,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--tb=short",
            "--junitxml",
            str(output / "legacy.xml"),
            str(target / "backend/tests"),
        )
