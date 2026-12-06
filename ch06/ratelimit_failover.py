"""第 6 章：限流（令牌桶）+ 供应商故障切换（降级链）。

降级链口径：主后端 → 备用后端 → 本地抽取式兜底。
演示流程：
1) 令牌桶以固定速率放行，突发请求被拒（429 语义）；
2) 主后端人为关停后，请求自动落到备用后端；
3) 两个后端都不可用时，落到抽取式兜底——服务降级但不中断。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402


class TokenBucket:
    """每用户一个桶：容量 burst，速率 rate/s 补充。"""

    def __init__(self, rate: float, burst: int):
        self.rate, self.burst = rate, burst
        self.buckets: dict[str, tuple[float, float]] = {}

    def allow(self, user: str) -> bool:
        now = time.monotonic()
        tokens, last = self.buckets.get(user, (float(self.burst), now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        if tokens >= 1:
            self.buckets[user] = (tokens - 1, now)
            return True
        self.buckets[user] = (tokens, now)
        return False


class Backend:
    def __init__(self, name: str):
        self.name = name
        self.up = True

    def generate(self, question: str) -> str:
        if not self.up:
            raise ConnectionError(f"{self.name} unavailable")
        return f"[{self.name}] 已根据知识库生成回答：{question}"


class DegradingQA:
    def __init__(self, primary: Backend, secondary: Backend):
        self.chain = [primary, secondary]
        self.kb = get_kb()
        self.served_by: dict[str, int] = {}

    def ask(self, question: str) -> dict:
        for b in self.chain:
            try:
                ans = b.generate(question)
                self.served_by[b.name] = self.served_by.get(b.name, 0) + 1
                return {"answer": ans, "served_by": b.name, "degraded": b is not self.chain[0]}
            except ConnectionError:
                continue
        result = self.kb.answer(question)
        self.served_by["extractive-fallback"] = self.served_by.get("extractive-fallback", 0) + 1
        return {"answer": result["answer"], "served_by": "extractive-fallback", "degraded": True}


def main() -> int:
    # 1) 限流：桶容量 3、每秒补 1，发 6 个突发请求
    bucket = TokenBucket(rate=1.0, burst=3)
    results = [bucket.allow("user-a") for _ in range(6)]
    print(f"token bucket burst of 6 (burst=3): allowed={sum(results)} rejected={6 - sum(results)}")
    assert sum(results) == 3
    time.sleep(1.1)
    print(f"after 1.1s refill: allowed={bucket.allow('user-a')}")

    # 2) 降级链
    primary, secondary = Backend("primary-cloud"), Backend("backup-cloud")
    qa = DegradingQA(primary, secondary)
    q = "HY-K55 的润滑油更换周期是多少？"
    print("phase1 both up:      ", qa.ask(q)["served_by"])
    primary.up = False  # 人为关停主后端，模拟供应商故障
    print("phase2 primary down: ", qa.ask(q)["served_by"])
    secondary.up = False
    out = qa.ask(q)
    print("phase3 both down:    ", out["served_by"], "| answer:", out["answer"][:40])
    print("served_by counts:", qa.served_by)
    return 0 if qa.served_by.get("extractive-fallback") == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
