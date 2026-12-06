"""第 1 章：上线检查的基线服务。

把第二部的设备知识库问答包成最小 FastAPI 服务：
- GET  /health  存活探针（上线检查清单第一项：服务要能被探活）
- POST /ask     问答端点，返回答案与引用来源

生成方式由环境变量决定（读者面口径，见 README）：
- LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 指向任意 OpenAI 兼容端点时，
  检索结果作为上下文交给模型生成；
- 未配置时退回抽取式回答，保证无钥环境也能跑通基线。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

app = FastAPI(title="device-kb-qa", version="0.1.0")


class AskRequest(BaseModel):
    question: str
    user: str = "anonymous"


class AskResponse(BaseModel):
    answer: str
    sources: list[str]
    mode: str
    latency_ms: float


def llm_generate(question: str, context: str) -> str | None:
    base_url = os.environ.get("LLM_BASE_URL")
    model = os.environ.get("LLM_MODEL")
    if not base_url or not model:
        return None
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=os.environ.get("LLM_API_KEY", "not-needed"))
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是设备知识库问答助手。只依据给定上下文回答，并注明文档编号。"},
            {"role": "user", "content": f"上下文：\n{context}\n\n问题：{question}"},
        ],
        temperature=0,
    )
    return resp.choices[0].message.content


@app.get("/health")
def health():
    return {"status": "ok", "docs": len(get_kb().docs)}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    t0 = time.perf_counter()
    kb = get_kb()
    hits = kb.search(req.question, top_k=3)
    context = "\n\n".join(h["text"][:800] for h in hits)
    generated = llm_generate(req.question, context)
    if generated is not None:
        answer, mode = generated, "llm"
        sources = [h["doc_id"] for h in hits]
    else:
        result = kb.answer(req.question)
        answer, mode, sources = result["answer"], "extractive", result["sources"]
    return AskResponse(
        answer=answer,
        sources=sources,
        mode=mode,
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8001")))
