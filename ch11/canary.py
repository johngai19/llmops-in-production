"""第 11 章：灰度切分与一键回滚。

- 分流：对 user_id 做稳定哈希，按百分比把流量切给新版本——
  同一用户始终落到同一版本（否则 A/B 指标会被跨版请求污染）；
- 回滚：一个开关文件（或配置项）把比例瞬间归零，全部流量回旧版，
  不需要重新部署。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
FLAG = HERE / "canary_config.json"


def load_config() -> dict:
    return json.loads(FLAG.read_text(encoding="utf-8"))


def route(user_id: str, cfg: dict) -> str:
    if cfg.get("rollback", False):
        return "stable"
    bucket = int(hashlib.md5(user_id.encode()).hexdigest(), 16) % 100
    return "canary" if bucket < cfg["canary_percent"] else "stable"


def set_canary(percent: int, rollback: bool = False) -> None:
    FLAG.write_text(
        json.dumps({"canary_percent": percent, "rollback": rollback}, indent=2),
        encoding="utf-8",
    )
    print(f"config: canary_percent={percent} rollback={rollback}")


def distribution(n: int = 1000) -> dict:
    cfg = load_config()
    counts = {"stable": 0, "canary": 0}
    for i in range(n):
        counts[route(f"user-{i}", cfg)] += 1
    return counts


def main() -> int:
    set_canary(10)
    d = distribution()
    print(f"10% canary over 1000 users: {d}")
    assert 60 <= d["canary"] <= 140, "hash split should be roughly proportional"

    # 同一用户多次路由结果稳定
    cfg = load_config()
    assert len({route("user-42", cfg) for _ in range(50)}) == 1
    print("stable routing for same user: ok")

    set_canary(10, rollback=True)  # 一键回滚
    d = distribution()
    print(f"after rollback: {d}")
    assert d["canary"] == 0

    set_canary(50)
    d = distribution()
    print(f"50% canary over 1000 users: {d}")
    set_canary(10)  # 恢复演示初始配置
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
