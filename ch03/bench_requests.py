"""第 3 章：对 vLLM 的 OpenAI 兼容端点打一组并发请求，观察连续批处理。

服务先由 serve_vllm.sh 起在本机 8000 端口。本脚本以固定并发发 N 个请求，
统计总耗时、吞吐（req/s 与 output tok/s）与单请求延迟分布。
用法：python bench_requests.py [--requests 16] [--concurrency 8]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time

import httpx

PROMPTS = [
    "用一句话说明空压机润滑油的更换周期。",
    "用一句话说明冷却液更换的注意事项。",
    "用一句话说明空气滤芯清洁的周期。",
    "用一句话说明皮带张紧检查的要点。",
]


async def one(client: httpx.AsyncClient, model: str, idx: int, sem: asyncio.Semaphore) -> dict:
    async with sem:
        t0 = time.perf_counter()
        r = await client.post(
            "/v1/chat/completions",
            json={
                "model": model,
                "messages": [{"role": "user", "content": PROMPTS[idx % len(PROMPTS)]}],
                "max_tokens": 64,
                "temperature": 0,
            },
            timeout=300,
        )
        r.raise_for_status()
        body = r.json()
        return {
            "idx": idx,
            "latency_s": round(time.perf_counter() - t0, 3),
            "completion_tokens": body["usage"]["completion_tokens"],
        }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--requests", type=int, default=16)
    ap.add_argument("--concurrency", type=int, default=8)
    args = ap.parse_args()

    async with httpx.AsyncClient(base_url=args.base) as client:
        models = (await client.get("/v1/models", timeout=30)).json()
        model = models["data"][0]["id"]
        print(f"served model: {model}")
        sem = asyncio.Semaphore(args.concurrency)
        t0 = time.perf_counter()
        results = await asyncio.gather(
            *(one(client, model, i, sem) for i in range(args.requests))
        )
        total = time.perf_counter() - t0
    toks = sum(r["completion_tokens"] for r in results)
    lats = sorted(r["latency_s"] for r in results)
    print(f"requests={args.requests} concurrency={args.concurrency} wall={total:.2f}s")
    print(f"throughput: {args.requests / total:.2f} req/s, {toks / total:.1f} output tok/s")
    print(f"latency s: min={lats[0]} p50={lats[len(lats)//2]} max={lats[-1]}")
    print(json.dumps(results[:4], ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
