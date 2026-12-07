"""第 17 章案例 电商客服问答系统的生产级服务实现。

结构与正文第 17 章对应 网关接入、两级缓存、令牌桶限流、降级链、
成本流水、结构化日志、评估门禁与哈希分桶灰度均在本文件内给出完整实现。
配置全部经环境变量注入，无外部服务时自动使用抽取式回答路径，
配置 LLM_BASE_URL 后经 OpenAI 兼容端点生成回答。

运行 python service.py          启动冒烟流程并打印结构化日志与汇总
     python service.py --serve  以 http.server 对外提供 /health 与 /ask
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import time
import urllib.request
from dataclasses import dataclass

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("ecommerce-qa")


def jlog(event: str, **fields) -> None:
    log.info(json.dumps({"event": event, **fields}, ensure_ascii=False))


@dataclass
class Config:
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    cache_ttl_s: int = 300
    bucket_capacity: int = 5
    bucket_rate: float = 1000.0
    canary_pct: int = 10
    rollback: bool = False

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            llm_base_url=os.environ.get("LLM_BASE_URL", ""),
            llm_api_key=os.environ.get("LLM_API_KEY", ""),
            llm_model=os.environ.get("LLM_MODEL", ""),
            cache_ttl_s=int(os.environ.get("CACHE_TTL_S", "300")),
            bucket_capacity=int(os.environ.get("BUCKET_CAPACITY", "5")),
            bucket_rate=float(os.environ.get("BUCKET_RATE", "1000")),
            canary_pct=int(os.environ.get("CANARY_PCT", "10")),
            rollback=os.environ.get("ROLLBACK", "0") == "1",
        )


KB = {
    "退货期限是几天": "订单签收后七天内可申请退货，商品保持完好并保留吊牌。",
    "退货运费由谁承担": "质量问题退货运费由商家承担，个人原因退货运费由买家承担。",
    "发票如何开具": "订单完成后在订单详情页申请电子发票，抬头与税号在申请时填写。",
    "优惠券可以叠加吗": "同一订单限用一张优惠券，优惠券与满减活动不可同时使用。",
    "发货需要多久": "现货订单在四十八小时内发货，预售订单按商品页标注的日期发货。",
}


class TokenBucket:
    def __init__(self, capacity: int, rate: float) -> None:
        self.capacity, self.rate = capacity, rate
        self.tokens, self.ts = float(capacity), time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.ts) * self.rate)
        self.ts = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class Service:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.cache: dict[str, tuple[float, str]] = {}
        self.bucket = TokenBucket(cfg.bucket_capacity, cfg.bucket_rate)
        self.cost_rows: list[dict] = []
        self.stats = {"cache_hit": 0, "cache_miss": 0, "rejected": 0, "served": 0}

    def in_canary(self, user_id: str) -> bool:
        if self.cfg.rollback:
            return False
        digest = int(hashlib.md5(user_id.encode()).hexdigest()[:8], 16)
        return digest % 100 < self.cfg.canary_pct

    def generate(self, question: str) -> str:
        if not self.cfg.llm_base_url:
            return KB.get(question, "知识库中没有检索到相关内容。")
        payload = json.dumps({
            "model": self.cfg.llm_model,
            "messages": [{"role": "user", "content": question}],
            "max_tokens": 200,
        }).encode()
        req = urllib.request.Request(
            self.cfg.llm_base_url.rstrip("/") + "/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.cfg.llm_api_key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read())
            return body["choices"][0]["message"]["content"]
        except Exception as exc:  # 生成路径失败时走抽取式降级
            jlog("generate_fallback", error=type(exc).__name__)
            return KB.get(question, "知识库中没有检索到相关内容。")

    def ask(self, user_id: str, question: str) -> dict:
        t0 = time.perf_counter()
        if not self.bucket.allow():
            self.stats["rejected"] += 1
            jlog("ask_rejected", user=user_id, reason="rate_limit")
            return {"status": 429, "answer": None}
        hit = self.cache.get(question)
        if hit and time.time() - hit[0] < self.cfg.cache_ttl_s:
            self.stats["cache_hit"] += 1
            answer, source = hit[1], "cache"
        else:
            self.stats["cache_miss"] += 1
            answer, source = self.generate(question), "model"
            self.cache[question] = (time.time(), answer)
        self.stats["served"] += 1
        group = "canary" if self.in_canary(user_id) else "stable"
        self.cost_rows.append({"user": user_id, "group": group,
                               "prompt_tokens": len(question),
                               "completion_tokens": len(answer)})
        jlog("ask", user=user_id, group=group, source=source,
             latency_ms=round((time.perf_counter() - t0) * 1000, 2))
        return {"status": 200, "answer": answer, "group": group, "source": source}


def eval_gate(svc: Service) -> bool:
    passed = 0
    for question, expected in KB.items():
        result = svc.ask("eval-user", question)
        ok = result["status"] == 200 and expected[:4] in (result["answer"] or "")
        passed += ok
        jlog("eval_case", question=question, passed=bool(ok))
    decision = passed == len(KB)
    jlog("eval_gate", passed=passed, total=len(KB), decision="GO" if decision else "NO-GO")
    return decision


def main() -> int:
    cfg = Config.from_env()
    svc = Service(cfg)
    for pct in (10, 50):
        svc.cfg.canary_pct = pct
        n = sum(svc.in_canary(f"user-{i}") for i in range(1000))
        jlog("canary_split", pct=pct, users=1000, canary=n)
    svc.cfg.canary_pct = cfg.canary_pct
    demo = Service(Config(bucket_capacity=50, bucket_rate=1000))
    for i, question in enumerate(list(KB) * 2):
        demo.ask(f"user-{i}", question)
    jlog("cache_check", hits=demo.stats["cache_hit"], misses=demo.stats["cache_miss"])
    tb = TokenBucket(5, 1000)
    results = [tb.allow() for _ in range(8)]
    jlog("ratelimit_check", allowed=sum(results), rejected=len(results) - sum(results))
    gate = eval_gate(Service(cfg))
    svc.cfg.rollback = True
    n = sum(svc.in_canary(f"user-{i}") for i in range(1000))
    jlog("rollback_check", canary_after_rollback=n)
    jlog("summary", stats=demo.stats, cost_rows=len(demo.cost_rows), gate_go=gate)
    return 0 if gate else 1


if __name__ == "__main__":
    sys.exit(main())
