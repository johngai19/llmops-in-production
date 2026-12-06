"""第 5 章：精确缓存与语义缓存。

- ExactCache：问题文本规范化后做键，命中直接返回，TTL 控制失效；
- SemanticCache：字符 n 元组哈希向量 + 余弦相似度，问法不同但语义
  相近的问题也能命中，阈值决定“相近”的口径。
两者共用同一份统计口径：hits / misses / 命中率。
"""
from __future__ import annotations

import hashlib
import math
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402


def normalize(q: str) -> str:
    return re.sub(r"[\s？?！!。，、]", "", q.lower())


class ExactCache:
    def __init__(self, ttl_s: float = 60.0):
        self.ttl = ttl_s
        self.store: dict[str, tuple[float, dict]] = {}
        self.hits = self.misses = 0

    def get(self, q: str):
        key = hashlib.sha256(normalize(q).encode()).hexdigest()
        item = self.store.get(key)
        if item and time.time() - item[0] < self.ttl:
            self.hits += 1
            return item[1]
        self.misses += 1
        return None

    def put(self, q: str, value: dict):
        key = hashlib.sha256(normalize(q).encode()).hexdigest()
        self.store[key] = (time.time(), value)


def embed(text: str, dim: int = 1024) -> list[float]:
    """无外部模型的教学版嵌入：复用检索的切分（词元+字符二元组）
    哈希到固定维度并归一化。真实系统这里换成嵌入模型，接口不变。"""
    from shared.kb import tokenize

    vec = [0.0] * dim
    for tok in tokenize(text):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class SemanticCache:
    def __init__(self, threshold: float = 0.75):
        self.threshold = threshold
        self.entries: list[tuple[list[float], str, dict]] = []
        self.hits = self.misses = 0

    def get(self, q: str):
        v = embed(q)
        best, best_sim = None, 0.0
        for ev, oq, val in self.entries:
            sim = cosine(v, ev)
            if sim > best_sim:
                best, best_sim = val, sim
        if best is not None and best_sim >= self.threshold:
            self.hits += 1
            return best, round(best_sim, 3)
        self.misses += 1
        return None, round(best_sim, 3)

    def put(self, q: str, value: dict):
        self.entries.append((embed(q), q, value))


def main() -> int:
    kb = get_kb()
    exact, sem = ExactCache(), SemanticCache(threshold=0.60)

    script = [
        ("HY-K55 的润滑油更换周期是多少？", "exact-miss"),
        ("HY-K55 的润滑油更换周期是多少？", "exact-hit"),
        ("HY-K55 的润滑油更换周期是多久？", "semantic"),
        ("HY-K75 的冷却液更换周期是多少个月？", "miss"),
        ("HY-K75 的冷却液更换周期是多久？", "semantic"),
    ]
    for q, kind in script:
        e = exact.get(q)
        if e is not None:
            print(f"[exact HIT] {q}")
            continue
        s, sim = sem.get(q)
        if s is not None:
            print(f"[semantic HIT sim={sim}] {q}")
            exact.put(q, s)
            continue
        ans = kb.answer(q)
        exact.put(q, ans)
        sem.put(q, ans)
        print(f"[miss sim={sim}] {q} -> {ans['sources']}")
    print(f"exact: hits={exact.hits} misses={exact.misses}")
    print(f"semantic: hits={sem.hits} misses={sem.misses}")
    return 0 if exact.hits >= 1 and sem.hits >= 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
