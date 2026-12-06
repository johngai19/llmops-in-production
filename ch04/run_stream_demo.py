"""第 4 章运行脚本：验证流式输出与背压。

1) 单个流式请求：打印逐段到达的时间戳，证明是增量返回而非整包返回；
2) 并发突发：同时发 20 个流式请求（上限 并发4+排队8），
   预期一部分被 429 拒绝——背压生效的证据。
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8004"
Q = "HY-K55 的润滑油更换周期是多少？"


async def wait_health(client: httpx.AsyncClient) -> bool:
    for _ in range(60):
        try:
            r = await client.get(BASE + "/health", timeout=2)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return False


async def one_stream(client: httpx.AsyncClient, idx: int) -> tuple[int, int]:
    chunks = 0
    try:
        async with client.stream("POST", BASE + "/ask/stream", json={"question": Q}, timeout=60) as r:
            if r.status_code != 200:
                return r.status_code, 0
            async for line in r.aiter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    chunks += 1
        return 200, chunks
    except Exception as e:
        print(f"req {idx} error: {e}")
        return -1, 0


async def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).parent / "stream_app.py")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        async with httpx.AsyncClient() as client:
            if not await wait_health(client):
                print("FAIL: service not reachable")
                return 1
            # 1) 流式时序
            t0 = time.perf_counter()
            stamps = []
            async with client.stream("POST", BASE + "/ask/stream", json={"question": Q}, timeout=60) as r:
                async for line in r.aiter_lines():
                    if line.startswith("data: "):
                        stamps.append(round(time.perf_counter() - t0, 2))
            print(f"stream: {len(stamps)} chunks, first at {stamps[0]}s, last at {stamps[-1]}s")
            assert len(stamps) > 3 and stamps[-1] > stamps[0]

            # 2) 并发突发与背压
            results = await asyncio.gather(*(one_stream(client, i) for i in range(20)))
            ok = sum(1 for s, _ in results if s == 200)
            rejected = sum(1 for s, _ in results if s == 429)
            print(f"burst of 20: ok={ok} rejected(429)={rejected}")
            health = (await client.get(BASE + "/health")).json()
            print("final stats:", health["stats"])
            return 0 if rejected > 0 and ok > 0 else 1
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
