"""第 12 章：线上样本回流管线。

输入：服务日志（JSONL，每行一条问答记录，字段见 make_sample_log）。
输出：待标注样本池（JSONL），处理口径：
- 脱敏：去掉 user 原值，只留哈希前缀；
- 分池：无来源命中的进 failure 池（优先标注），其余进 general 池抽样；
- 去重：同问题只留一条。
样本池经人工标注后回灌评估集（第 9 章），形成闭环。
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

HERE = Path(__file__).parent
LOG = HERE / "service_log.jsonl"


def make_sample_log(n: int = 40) -> None:
    """用贯穿项目真实跑一遍问答，生成形态真实的服务日志。"""
    kb = get_kb()
    questions = [
        "HY-K55 的润滑油更换周期是多少？",
        "HY-K75 的冷却液更换周期是多少个月？",
        "HY-B200 报故障码 EB01 应如何处理？",
        "HY-D200 的空气滤芯清洁周期是多少？",
        "设备保修期内可以自己拆油泵吗？",  # 知识库外问题，制造失败样本
        "HY-K55 的皮带张紧检查周期是多少小时？",
    ]
    rng = random.Random(42)
    with LOG.open("w", encoding="utf-8") as f:
        for i in range(n):
            q = rng.choice(questions)
            r = kb.answer(q)
            f.write(
                json.dumps(
                    {
                        "ts": f"2026-12-0{1 + i % 6}T10:{i % 60:02d}:00Z",
                        "user": f"customer-{rng.randint(1, 9)}",
                        "question": q,
                        "answer": r["answer"],
                        "sources": r["sources"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(f"wrote {n} log lines -> {LOG.name}")


def reflow(sample_rate: float = 0.5) -> dict:
    rng = random.Random(7)
    seen: set[str] = set()
    pools: dict[str, list[dict]] = {"failure": [], "general": []}
    for line in LOG.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["question"] in seen:
            continue
        seen.add(r["question"])
        sample = {
            "question": r["question"],
            "answer_online": r["answer"],
            "sources_online": r["sources"],
            "user_hash": hashlib.sha256(r["user"].encode()).hexdigest()[:8],
            "label": None,  # 待人工标注
        }
        if not r["sources"]:
            pools["failure"].append(sample)
        elif rng.random() < sample_rate:
            pools["general"].append(sample)
    for name, rows in pools.items():
        out = HERE / f"pool_{name}.jsonl"
        with out.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"pool {name}: {len(rows)} samples -> {out.name}")
    return pools


if __name__ == "__main__":
    make_sample_log()
    pools = reflow()
    raise SystemExit(0 if pools["failure"] or pools["general"] else 1)
