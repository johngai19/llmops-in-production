"""第 1 章运行脚本：起基线服务并执行上线检查的最小冒烟。

检查项：/health 可达、/ask 对评估集样本问题能返回带来源的答案。
用法：python run_check.py（自动拉起服务子进程，结束后关闭）
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8001"


def post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).parent / "app.py")],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(BASE + "/health", timeout=2) as r:
                    health = json.loads(r.read())
                break
            except Exception:
                time.sleep(0.5)
        else:
            print("FAIL: /health not reachable")
            return 1
        print("health:", health)

        eval_path = Path(__file__).parent.parent / "shared" / "eval.jsonl"
        cases = [json.loads(l) for l in eval_path.read_text(encoding="utf-8").splitlines()[:5]]
        ok = 0
        for c in cases:
            out = post("/ask", {"question": c["q"], "user": "smoke"})
            hit = bool(set(out["sources"]) & set(c["gold"]))
            ok += hit
            print(f"{c['qid']} mode={out['mode']} sources={out['sources']} gold={c['gold']} hit={hit}")
            print(f"  answer: {out['answer'][:80]}")
        print(f"smoke: {ok}/{len(cases)} answers cited the gold document")
        return 0 if ok >= 3 else 1
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=10)
            tail = "\n".join(out.splitlines()[-5:])
            print("--- server log tail ---\n" + tail)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
