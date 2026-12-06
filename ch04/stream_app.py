"""第 4 章：流式输出 + 并发与背压。

- POST /ask/stream 以 SSE 逐段返回答案（模拟逐 token 生成）；
- 全局信号量限制同时在跑的生成数，超出的请求排队等待而不是
  无限堆积——队列也有上限，满了返回 429（背压要传到调用方）。
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "4"))
MAX_QUEUE = int(os.environ.get("MAX_QUEUE", "8"))

app = FastAPI(title="device-kb-stream", version="0.2.0")
_sem = asyncio.Semaphore(MAX_CONCURRENT)
_waiting = 0
_stats = {"completed": 0, "rejected": 0, "inflight": 0}


class AskRequest(BaseModel):
    question: str
    user: str = "anonymous"


async def token_stream(answer: str):
    # 把抽取式答案按短语切开，模拟逐段生成；真实系统里这里是模型增量输出
    for i in range(0, len(answer), 6):
        yield f"data: {answer[i:i+6]}\n\n"
        await asyncio.sleep(0.05)
    yield "data: [DONE]\n\n"


@app.get("/health")
def health():
    return {"status": "ok", "stats": _stats, "max_concurrent": MAX_CONCURRENT}


@app.post("/ask/stream")
async def ask_stream(req: AskRequest):
    global _waiting
    if _waiting >= MAX_QUEUE:
        _stats["rejected"] += 1
        raise HTTPException(status_code=429, detail="queue full, backpressure")
    _waiting += 1
    try:
        await _sem.acquire()
    finally:
        _waiting -= 1
    _stats["inflight"] += 1

    async def gen():
        try:
            result = get_kb().answer(req.question)
            async for chunk in token_stream(result["answer"]):
                yield chunk
        finally:
            _stats["inflight"] -= 1
            _stats["completed"] += 1
            _sem.release()

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/ask")
async def ask(req: AskRequest):
    """非流式版本，供第 15 章压测使用：同样的信号量背压口径。"""
    global _waiting
    if _waiting >= MAX_QUEUE:
        _stats["rejected"] += 1
        raise HTTPException(status_code=429, detail="queue full, backpressure")
    _waiting += 1
    t0 = time.perf_counter()
    try:
        async with _sem:
            _stats["inflight"] += 1
            try:
                result = get_kb().answer(req.question)
                await asyncio.sleep(0.05)  # 模拟一次短生成
                _stats["completed"] += 1
                return {
                    "answer": result["answer"],
                    "sources": result["sources"],
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            finally:
                _stats["inflight"] -= 1
    finally:
        _waiting -= 1


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8004")))
