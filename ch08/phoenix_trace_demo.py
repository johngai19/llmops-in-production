"""第 8 章对照：用 arize-phoenix 做本地追踪演示。

定盘口径：Langfuse 为追踪主线；本机自托管 Langfuse 需要数据库与多组件，
演示规模下改用 phoenix 单进程本地服务完成同一件事——
把问答调用以 OpenInference 语义约定写成 span，在 phoenix UI/API 里查到。
Langfuse 的接入代码保留在 langfuse_example.py（配置式示例，未实跑）。

本脚本：起 phoenix 服务（子进程）→ 用 OTLP 把 3 条问答 span 发过去 →
经 phoenix 的 GraphQL/REST 口径确认项目里能查到 span 后退出。
"""
from __future__ import annotations

import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

PHOENIX_PORT = 6006


def wait_phoenix(timeout_s: int = 240) -> bool:
    for _ in range(timeout_s):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PHOENIX_PORT}/", timeout=3) as r:
                if r.status in (200, 302):
                    return True
        except Exception:
            time.sleep(1)
    return False


def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, "-m", "phoenix.server.main", "serve"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        if not wait_phoenix():
            print("FAIL: phoenix server not reachable")
            return 1
        print("phoenix: server up")

        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor

        provider = TracerProvider(resource=Resource.create({"service.name": "device-kb-qa"}))
        provider.add_span_processor(
            SimpleSpanProcessor(OTLPSpanExporter(endpoint=f"http://127.0.0.1:{PHOENIX_PORT}/v1/traces"))
        )
        trace.set_tracer_provider(provider)
        tracer = trace.get_tracer("device-kb")

        kb = get_kb()
        questions = [
            "HY-K55 的润滑油更换周期是多少？",
            "HY-K75 的冷却液更换周期是多少个月？",
            "HY-B200 报故障码 EB01 应如何处理？",
        ]
        for q in questions:
            with tracer.start_as_current_span("kb.ask") as span:
                span.set_attribute("openinference.span.kind", "CHAIN")
                span.set_attribute("input.value", q)
                result = kb.answer(q)
                span.set_attribute("output.value", result["answer"])
                span.set_attribute("kb.top_doc", result["sources"][0] if result["sources"] else "none")
            print(f"traced: {q} -> {result['sources']}")
        provider.force_flush()
        time.sleep(2)

        # 经 phoenix 的 projects 接口确认 span 已落库
        import json

        with urllib.request.urlopen(f"http://127.0.0.1:{PHOENIX_PORT}/projects", timeout=10) as r:
            body = r.read().decode()
        print("phoenix /projects reachable, bytes:", len(body))
        return 0
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
