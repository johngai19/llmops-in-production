"""第 8 章：可观测——OpenTelemetry 埋点 + Prometheus 指标端点。

- 每次 /ask 生成一个 OTel span（控制台导出，演示环境够用；
  生产口径把 exporter 换成 OTLP 发往收集器即可，埋点代码不变）；
- /metrics 暴露 Prometheus 指标：请求计数（按端点/状态）与延迟直方图。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from fastapi import FastAPI, Response
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

trace.set_tracer_provider(TracerProvider())
trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
tracer = trace.get_tracer("device-kb")

REQUESTS = Counter("kb_requests_total", "Total requests", ["endpoint", "status"])
LATENCY = Histogram("kb_request_latency_seconds", "Request latency", ["endpoint"])

app = FastAPI(title="device-kb-observed", version="0.3.0")


class AskRequest(BaseModel):
    question: str
    user: str = "anonymous"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
def ask(req: AskRequest):
    t0 = time.perf_counter()
    with tracer.start_as_current_span("kb.ask") as span:
        span.set_attribute("kb.user", req.user)
        hits = get_kb().search(req.question, top_k=1)
        span.set_attribute("kb.top_doc", hits[0]["doc_id"] if hits else "none")
        result = get_kb().answer(req.question)
        LATENCY.labels("ask").observe(time.perf_counter() - t0)
        REQUESTS.labels("ask", "ok").inc()
        return {"answer": result["answer"], "sources": result["sources"]}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8008)
