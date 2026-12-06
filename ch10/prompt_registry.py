"""第 10 章：提示版本化 + 配置变更审计。

- prompts/ 下每个提示一个文件，文件名带版本：answer_prompt.v1.txt；
- 注册表按“提示名 → 当前生效版本”取提示，加载时显式带版本，
  任何时刻都能回答“线上现在跑的是哪一版”；
- 每次版本切换写一条审计记录（谁、何时、从哪版到哪版、为什么）到
  audit_log.jsonl——配置变更和代码变更一样要留痕。
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
PROMPTS = HERE / "prompts"
STATE = HERE / "active_versions.json"
AUDIT = HERE / "audit_log.jsonl"


def load_prompt(name: str, version: str) -> str:
    path = PROMPTS / f"{name}.{version}.txt"
    return path.read_text(encoding="utf-8")


def prompt_checksum(name: str, version: str) -> str:
    return hashlib.sha256(load_prompt(name, version).encode()).hexdigest()[:12]


def active_versions() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {}


def activate(name: str, version: str, actor: str, reason: str) -> None:
    state = active_versions()
    old = state.get(name)
    state[name] = version
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "prompt": name,
        "from": old,
        "to": version,
        "checksum": prompt_checksum(name, version),
        "reason": reason,
    }
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"activated {name}: {old} -> {version} (checksum {record['checksum']}) by {actor}: {reason}")


def render(name: str, **kwargs) -> str:
    version = active_versions()[name]
    return load_prompt(name, version).format(**kwargs)


def main() -> int:
    activate("answer_prompt", "v1", actor="demo", reason="初始上线版本")
    print("rendered with v1:")
    print(render("answer_prompt", context="（上下文略）", question="润滑油周期？")[:100])
    activate("answer_prompt", "v2", actor="demo", reason="v2 增加引用格式要求")
    print("rendered with v2:")
    print(render("answer_prompt", context="（上下文略）", question="润滑油周期？")[:100])
    print("--- audit log ---")
    print(AUDIT.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
