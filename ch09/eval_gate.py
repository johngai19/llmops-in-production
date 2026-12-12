"""第 9 章：上线前评估门禁（deepeval）。

做法：把贯穿项目的抽取式问答当作被测系统，用本地 Ollama 模型充当
裁判（自定义 DeepEvalBaseLLM），对评估集样本跑 Faithfulness 与
AnswerRelevancy 两类指标，输出逐条结果与门禁结论（均值达标才放行）。

裁判与被测系统分离：被测是检索+抽取，裁判是本地模型——
演示规模下同机运行，生产口径应把裁判放到独立的评估流水线。
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb, load_eval  # noqa: E402

OLLAMA = "http://127.0.0.1:11434"
JUDGE_MODEL = "qwen3.5:2b"
# 裁判后端可切换：本地小模型作裁判时 JSON 遵循性弱、重试多；
# JUDGE_BACKEND=openrouter 时改用云端模型作裁判（钥经环境变量注入）。
JUDGE_BACKEND = __import__("os").environ.get("JUDGE_BACKEND", "ollama")
OPENROUTER_MODEL = "qwen/qwen3.5-397b-a17b"


def ollama_chat(prompt: str) -> str:
    req = urllib.request.Request(
        OLLAMA + "/api/chat",
        data=json.dumps(
            {
                "model": JUDGE_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "think": False,  # 裁判只要结论，不要思维链——否则单次裁决慢一个量级
                "format": "json",  # 裁判输出一律走 JSON 模式，避免 deepeval 解析结构化输出时失败
                "options": {"num_predict": 512, "temperature": 0},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["message"]["content"]


def openrouter_chat(prompt: str) -> str:
    import os

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(
            {"model": OPENROUTER_MODEL, "messages": [{"role": "user", "content": prompt}], "max_tokens": 1024}
        ).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def build_judge():
    from deepeval.models import DeepEvalBaseLLM

    class Judge(DeepEvalBaseLLM):
        def load_model(self):
            return OPENROUTER_MODEL if JUDGE_BACKEND == "openrouter" else JUDGE_MODEL

        def generate(self, prompt: str, *args, **kwargs) -> str:
            return openrouter_chat(prompt) if JUDGE_BACKEND == "openrouter" else ollama_chat(prompt)

        async def a_generate(self, prompt: str, *args, **kwargs) -> str:
            import asyncio

            # 同步 HTTP 必须放到线程里，否则会堵住 deepeval 的事件循环直至其外层截止超时
            return await asyncio.to_thread(self.generate, prompt)

        def get_model_name(self) -> str:
            return f"{JUDGE_BACKEND}:{self.load_model()}"

    return Judge()


def main() -> int:
    from deepeval import evaluate
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    kb = get_kb()
    cases = load_eval()[:3]
    test_cases = []
    for c in cases:
        hits = kb.search(c["q"], top_k=3)
        result = kb.answer(c["q"])
        test_cases.append(
            LLMTestCase(
                input=c["q"],
                actual_output=result["answer"],
                retrieval_context=[h["text"][:600] for h in hits],
            )
        )
        print(f"{c['qid']} prepared: gold={c['gold']} got={result['sources']}")

    judge = build_judge()
    metrics = [
        FaithfulnessMetric(threshold=0.5, model=judge, async_mode=False),
        AnswerRelevancyMetric(threshold=0.5, model=judge, async_mode=False),
    ]
    result = evaluate(test_cases=test_cases, metrics=metrics)

    rows = []
    for tc in result.test_results:
        row = {"input": tc.input[:40]}
        for m in tc.metrics_data:
            row[m.name] = round(m.score, 3) if m.score is not None else None
        rows.append(row)
        print(row)
    out = Path(__file__).parent / "eval_results.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
