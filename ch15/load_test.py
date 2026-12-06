"""第 15 章：阶梯压测。

对第 4 章的 /ask 端点按 1 → 4 → 8 → 16 → 32 并发逐级加压，
每级固定请求数，产出吞吐与延迟分布（JSON + 控制台表）。
读数口径：本机演示规模，只用于说明方法与拐点形态，不外推生产容量。
"""
from __future__ import annotations

import asyncio
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8004"
Q = "HY-K55 的润滑油更换周期是多少？"
LEVELS = [1, 4, 8, 16, 32]
PER_LEVEL = 40


async def worker(client: httpx.AsyncClient, sem: asyncio.Semaphore, results: list):
    async with sem:
        t0 = time.perf_counter()
        try:
            r = await client.post(BASE + "/ask", json={"question": Q}, timeout=30)
            results.append((r.status_code, time.perf_counter() - t0))
        except Exception:
            results.append((0, time.perf_counter() - t0))


async def run_level(client: httpx.AsyncClient, concurrency: int) -> dict:
    sem = asyncio.Semaphore(concurrency)
    results: list = []
    t0 = time.perf_counter()
    await asyncio.gather(*(worker(client, sem, results) for _ in range(PER_LEVEL)))
    wall = time.perf_counter() - t0
    oks = [lat for s, lat in results if s == 200]
    rejected = sum(1 for s, _ in results if s == 429)
    oks.sort()
    return {
        "concurrency": concurrency,
        "requests": PER_LEVEL,
        "ok": len(oks),
        "rejected_429": rejected,
        "wall_s": round(wall, 2),
        "throughput_rps": round(len(oks) / wall, 2),
        "p50_ms": round(statistics.median(oks) * 1000, 1) if oks else None,
        "p95_ms": round(oks[int(len(oks) * 0.95) - 1] * 1000, 1) if oks else None,
    }


async def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).parent.parent / "ch04" / "stream_app.py")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(60):
                try:
                    if (await client.get(BASE + "/health", timeout=2)).status_code == 200:
                        break
                except Exception:
                    await asyncio.sleep(0.5)
            rows = []
            for level in LEVELS:
                row = await run_level(client, level)
                rows.append(row)
                print(row)
            out = Path(__file__).parent / "load_results.json"
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"wrote {out}")
            return 0
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
