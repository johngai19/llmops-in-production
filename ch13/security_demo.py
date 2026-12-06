"""第 13 章：安全运营三件小事。

1) 密钥经环境变量注入：代码只检查“在不在”，永不打印值；
   日志里要留痕时只留指纹（sha256 前 8 位），便于对账不便于盗用。
2) 输出校验（guardrails-ai）：自定义校验器要求答案必须带文档引用，
   不合规的输出被拦下并改走兜底文案。
3) 审计日志：每次校验拦截落盘一条记录（时间、原因、样本指纹）。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

HERE = Path(__file__).parent
AUDIT = HERE / "audit_log.jsonl"


def key_fingerprint(name: str) -> str | None:
    value = os.environ.get(name)
    if not value:
        return None
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def audit(event: dict) -> None:
    event = {"ts": datetime.now(timezone.utc).isoformat(), **event}
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    print("audit:", event)


def build_guard():
    """guardrails 校验器：答案必须包含形如 MAN-/PRO-/NOT- 的文档编号。"""
    import re

    from guardrails import Guard
    from guardrails.validators import Validator, register_validator, FailResult, PassResult

    @register_validator(name="requires-citation", data_type="string")
    class RequiresCitation(Validator):
        def validate(self, value, metadata):
            if re.search(r"\b(MAN|PRO|NOT)-\d{3}\b", value):
                return PassResult()
            return FailResult(error_message="answer has no document citation")

    return Guard().use(RequiresCitation(on_fail="exception"))


def guarded_answer(question: str) -> str:
    kb = get_kb()
    result = kb.answer(question)
    candidate = result["answer"]
    if result["sources"]:
        candidate = f"{candidate}（依据 {result['sources'][0]}）"
    guard = build_guard()
    try:
        validated = guard.validate(candidate)
        print("guard PASS:", str(validated.validated_output)[:60])
        return candidate
    except Exception as e:
        audit(
            {
                "event": "guardrail_block",
                "reason": "missing_citation",
                "question_fp": hashlib.sha256(question.encode()).hexdigest()[:8],
                "detail": str(e)[:120],
            }
        )
        return "该回答未通过输出校验（缺少可核查的文档引用），已拦截并记录。"


def main() -> int:
    fp = key_fingerprint("OPENROUTER_API_KEY")
    print(f"OPENROUTER_API_KEY present: {fp is not None}, fingerprint: {fp}")
    audit({"event": "key_check", "key": "OPENROUTER_API_KEY", "present": fp is not None, "fingerprint": fp})

    print("case1 (with citation):")
    guarded_answer("HY-K55 的润滑油更换周期是多少？")
    print("case2 (forces a citation-less answer through the guard):")
    guard = build_guard()
    try:
        guard.validate("润滑油大概两千小时换一次吧。")
        print("guard PASS (unexpected)")
        return 1
    except Exception as e:
        audit({"event": "guardrail_block", "reason": "missing_citation", "detail": str(e)[:120]})
        print("guard BLOCKED as expected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
