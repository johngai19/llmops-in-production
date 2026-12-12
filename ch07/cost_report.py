"""第 7 章：成本归属统计。

两步：
1) 生成用量日志：经 LiteLLM 的 Python SDK 对两个档位各发若干真实请求，
   把每次调用的 usage（token 数）与调用方（user / tier）写成 JSONL——
   这就是网关日志的最小形态；
2) 聚合：按 user × model 汇总请求数与 token，按单价表折算成本，
   输出归属表（CSV + 控制台）。

单价按成书时供应商价目填入（每百万 token，美元），价目变动时以供应商现行价目为准。
本地 Ollama 档位单价记 0——它的成本在电费与硬件，不在 token 账上，
报表里单列请求数正是为了让这种差异可见。
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
LOG = HERE / "usage_log.jsonl"

PRICE_PER_M = {  # (input, output) USD per 1M tokens, vendor list prices
    "ollama/qwen3.5:2b": (0.0, 0.0),
    "openrouter/qwen/qwen3.5-397b-a17b": (0.50, 3.60),
}

QUESTIONS = [
    "用一句话说明空压机润滑油的更换周期。",
    "用一句话说明冷却液的更换周期。",
    "用一句话说明空气滤芯的清洁周期。",
]


def generate_log() -> None:
    from litellm import completion

    plan = [
        ("alice", "ollama/qwen3.5:2b", {"api_base": "http://127.0.0.1:11434"}),
        ("bob", "ollama/qwen3.5:2b", {"api_base": "http://127.0.0.1:11434"}),
        ("alice", "openrouter/qwen/qwen3.5-397b-a17b", {}),
    ]
    rows = []
    for user, model, extra in plan:
        for q in QUESTIONS[:2]:
            resp = completion(
                model=model,
                messages=[{"role": "user", "content": q}],
                max_tokens=80,
                **extra,
            )
            u = resp.usage
            rows.append(
                {
                    "user": user,
                    "model": model,
                    "prompt_tokens": u.prompt_tokens,
                    "completion_tokens": u.completion_tokens,
                }
            )
            print(f"call user={user} model={model} usage={u.prompt_tokens}+{u.completion_tokens}")
    with LOG.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def aggregate() -> None:
    agg: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
    )
    for line in LOG.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        a = agg[(r["user"], r["model"])]
        a["requests"] += 1
        a["prompt_tokens"] += r["prompt_tokens"]
        a["completion_tokens"] += r["completion_tokens"]
        pin, pout = PRICE_PER_M.get(r["model"], (0.0, 0.0))
        a["cost_usd"] += (r["prompt_tokens"] * pin + r["completion_tokens"] * pout) / 1_000_000

    out_csv = HERE / "cost_by_user_model.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["user", "model", "requests", "prompt_tokens", "completion_tokens", "cost_usd"])
        for (user, model), a in sorted(agg.items()):
            w.writerow([user, model, a["requests"], a["prompt_tokens"], a["completion_tokens"], round(a["cost_usd"], 6)])
            print(f"{user:8s} {model:45s} req={a['requests']} tok={a['prompt_tokens']}+{a['completion_tokens']} cost=${a['cost_usd']:.6f}")
    total = sum(a["cost_usd"] for a in agg.values())
    print(f"total cost: ${total:.6f} -> {out_csv.name}")


if __name__ == "__main__":
    if "--aggregate-only" in sys.argv:
        aggregate()
    else:
        if not os.environ.get("OPENROUTER_API_KEY"):
            print("OPENROUTER_API_KEY missing; cloud rows will fail", file=sys.stderr)
        generate_log()
        aggregate()
