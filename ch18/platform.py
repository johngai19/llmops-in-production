"""第 18 章案例 多租户知识库平台的生产运营实现。

覆盖租户隔离与配额、成本归属与异常用量判定、容量压测口径、
数据回流分池与脱敏处理。配置经环境变量注入，日志为结构化 JSON。
运行 python platform.py 打印各环节结果，退出码 0 表示全部环节完成。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("kb-platform")


def jlog(event: str, **fields) -> None:
    log.info(json.dumps({"event": event, **fields}, ensure_ascii=False))


PRICE_PER_KTOKEN = {"kb-fast": 0.0, "kb-smart": 0.15, "kb-pro": 0.60}

TENANTS = {
    "team-a": {"quota_usd": 2.00, "models": ["kb-fast", "kb-smart"]},
    "team-b": {"quota_usd": 1.00, "models": ["kb-smart", "kb-pro"]},
    "team-c": {"quota_usd": 2.00, "models": ["kb-smart", "kb-pro"]},
}

USAGE = [
    ("team-a", "kb-smart", 420, 180), ("team-a", "kb-fast", 900, 300),
    ("team-b", "kb-smart", 300, 120), ("team-b", "kb-pro", 80, 40),
    ("team-c", "kb-pro", 150, 90), ("team-c", "kb-smart", 500, 200),
    ("team-b", "kb-pro", 4000, 2000),
]

LOAD_STEPS = [(1, 9.5, 100), (4, 39.5, 100), (8, 38.0, 198),
              (16, 39.0, 410), (32, 39.2, 820)]


@dataclass
class TenantGuard:
    spent: dict = field(default_factory=dict)

    def authorize(self, tenant: str, model: str) -> bool:
        cfg = TENANTS.get(tenant)
        if cfg is None:
            jlog("authorize_denied", tenant=tenant, reason="unknown_tenant")
            return False
        if model not in cfg["models"]:
            jlog("authorize_denied", tenant=tenant, model=model, reason="model_not_allowed")
            return False
        if self.spent.get(tenant, 0.0) >= cfg["quota_usd"]:
            jlog("authorize_denied", tenant=tenant, reason="quota_exhausted")
            return False
        return True


def cost_report() -> dict:
    totals: dict[str, float] = {}
    per_model: dict[str, int] = {}
    for tenant, model, prompt_tok, completion_tok in USAGE:
        amount = (prompt_tok + completion_tok) / 1000 * PRICE_PER_KTOKEN[model]
        totals[tenant] = totals.get(tenant, 0.0) + amount
        per_model[model] = per_model.get(model, 0) + 1
    for tenant in sorted(totals):
        quota = TENANTS[tenant]["quota_usd"]
        jlog("cost", tenant=tenant, amount_usd=round(totals[tenant], 4),
             quota_usd=quota, usage_pct=round(totals[tenant] / quota * 100, 1))
    return totals


def anomaly_check() -> None:
    by_tenant: dict[str, list[int]] = {}
    for tenant, _model, prompt_tok, completion_tok in USAGE:
        by_tenant.setdefault(tenant, []).append(prompt_tok + completion_tok)
    for tenant, sizes in sorted(by_tenant.items()):
        ordered = sorted(sizes)
        median = ordered[len(ordered) // 2]
        for size in sizes:
            if median and size > median * 5:
                jlog("anomaly", tenant=tenant, tokens=size, median=median,
                     rule="single_request_over_5x_median")


def capacity_decision() -> None:
    peak_rps = max(step[1] for step in LOAD_STEPS)
    for conc, rps, p50 in LOAD_STEPS:
        jlog("load_step", concurrency=conc, rps=rps, p50_ms=p50)
    jlog("capacity", peak_rps=peak_rps,
         decision="p50 at concurrency 16 reaches 410 ms; add one replica "
                    "or raise the service concurrency limit after checking "
                    "the backend quota")


PHONE = re.compile(r"1[3-9]\d{9}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def redact(text: str) -> str:
    text = PHONE.sub("[PHONE]", text)
    return EMAIL.sub("[EMAIL]", text)


def reflow_demo() -> None:
    samples = [
        {"user": "user-1", "q": "退货电话是 13800138000 吗", "score": 0.82},
        {"user": "user-2", "q": "发票问题联系 billing@example.com", "score": 0.77},
        {"user": "user-3", "q": "某个知识库外的问题", "score": 0.12},
        {"user": "user-1", "q": "退货电话是 13800138000 吗", "score": 0.82},
    ]
    seen, general, failure = set(), 0, 0
    for sample in samples:
        key = hashlib.sha256(sample["q"].encode()).hexdigest()[:16]
        if key in seen:
            continue
        seen.add(key)
        cleaned = redact(sample["q"])
        if sample["score"] >= 0.30:
            general += 1
        else:
            failure += 1
        jlog("reflow_sample", user_hash=hashlib.sha256(sample["user"].encode()).hexdigest()[:8],
             question=cleaned, pool="general" if sample["score"] >= 0.30 else "failure")
    jlog("reflow_summary", unique=len(seen), general=general, failure=failure)


def main() -> int:
    guard = TenantGuard()
    checks = [guard.authorize("team-a", "kb-smart"),
              guard.authorize("team-a", "kb-pro"),
              guard.authorize("team-x", "kb-smart")]
    jlog("authorize_checks", results=checks)
    cost_report()
    anomaly_check()
    capacity_decision()
    reflow_demo()
    return 0


if __name__ == "__main__":
    sys.exit(main())
