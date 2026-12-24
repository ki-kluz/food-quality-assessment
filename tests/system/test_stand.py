"""Измерения на локальном стенде выполняются отдельно от инструментированного прогона."""

import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from app import ocr
from app.embed import embed, vec
from support import API, M, scan, srs, upload, user, users


@pytest.fixture(scope="module")
def ready(client):
    ocr.warmup()


@srs("FR-005", "FR-007", "FR-012", "FR-020", "FR-021", "NFR-002")
@pytest.mark.parametrize("ext", ["png", "jpg"])
def test_label(client, ready, uid, ext):
    data = (Path(__file__).parents[1] / "data" / ("label." + ext)).read_bytes()
    start = time.perf_counter()
    r = upload(client, uid, data, "same.png")
    elapsed = time.perf_counter() - start
    assert r.status_code == 200
    assert r.json()["text"].lower() == M and r.json()["confidence"] > 0
    assert elapsed <= 20


@srs("NFR-001", "NFR-002", "NFR-007")
def test_mixed_load(client, ready, label):
    barrier = threading.Barrier(20, timeout=30)

    def work(i):
        uid = next(users)
        barrier.wait()
        start = time.perf_counter()
        if i % 2 == 0:
            result = scan(client, uid)
            assert result["rated"] and result["full"] == M and result["negatives"]
            limit = 10
        else:
            image = upload(client, uid, label)
            assert image.status_code == 200 and image.json()["text"].lower() == M
            limit = 20
        return time.perf_counter() - start, limit

    with ThreadPoolExecutor(20) as pool:
        timings = list(pool.map(work, range(20)))
    assert all(t <= limit for t, limit in timings), timings


@srs("NFR-005")
@pytest.mark.parametrize("word", ["молоко", "абракадабра"])
def test_vector_latency(sql, word):
    vector = vec(embed([word])[0])
    result = sql(
        "EXPLAIN (ANALYZE, FORMAT JSON) SELECT alias_text FROM ingredient_alias "
        "ORDER BY embedding <=> $1::vector LIMIT 1",
        vector,
    )
    import json

    assert json.loads(result[0][0])[0]["Execution Time"] <= 200


def test_restore(isolated, client, uid, tmp_path):
    import asyncio

    import asyncpg

    pg = Path(os.environ["FOODQA_PG_BIN"])
    backup = tmp_path / "copy.dump"
    scan(client, uid)
    blocked = client.put(API + f"admin/users/{uid}", headers=user(42), json={"blocked": True})
    assert blocked.is_success
    subprocess.run([pg / "pg_dump", "-Fc", "-f", backup, "lab_evidence"], check=True)
    subprocess.run([pg / "createdb", "lab_restore"], check=True)
    subprocess.run([pg / "pg_restore", "--exit-on-error", "-d", "lab_restore", backup], check=True)

    async def snapshot(url):
        conn = await asyncpg.connect(url)
        try:
            return {
                table: await conn.fetchrow(
                    f"SELECT COUNT(*), md5(string_agg(t::text,',' ORDER BY t::text)) FROM {table} t"
                )
                for table in (
                    "ingredient",
                    "ingredient_category",
                    "ingredient_category_link",
                    "ingredient_alias",
                    "users",
                    "blocked_users",
                    "assessment",
                    "assessment_item",
                )
            }
        finally:
            await conn.close()

    assert asyncio.run(snapshot(isolated)) == asyncio.run(
        snapshot(isolated.replace("/lab_evidence?", "/lab_restore?"))
    )
