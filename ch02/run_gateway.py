"""第 2 章运行脚本：起 LiteLLM proxy，两个档位各打一次真实请求。

前置：
- 本地 Ollama 在 127.0.0.1:11434 已拉起配置中的模型；
- OPENROUTER_API_KEY 与 LITELLM_MASTER_KEY 经环境变量注入。
用法：python run_gateway.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:4000"
HERE = Path(__file__).parent


def chat(model: str, prompt: str) -> dict:
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(
            {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 120}
        ).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ['LITELLM_MASTER_KEY']}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def main() -> int:
    env = dict(os.environ)
    env.setdefault("LITELLM_MASTER_KEY", "sk-change-me")
    proc = subprocess.Popen(
        [str(Path(sys.executable).parent / "litellm"), "--config", str(HERE / "litellm_config.yaml"), "--port", "4000"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    os.environ.setdefault("LITELLM_MASTER_KEY", env["LITELLM_MASTER_KEY"])
    try:
        for _ in range(90):
            try:
                with urllib.request.urlopen(BASE + "/health/liveliness", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(1)
        else:
            print("FAIL: litellm proxy not reachable")
            return 1
        print("proxy: liveliness ok")

        prompt = "用一句话说明空压机润滑油更换周期与什么有关。"
        for tier in ("kb-fast", "kb-smart"):
            t0 = time.perf_counter()
            out = chat(tier, prompt)
            dt = time.perf_counter() - t0
            usage = out.get("usage", {})
            print(f"[{tier}] model={out.get('model')} {dt:.2f}s usage={usage}")
            print(f"  reply: {out['choices'][0]['message']['content'][:120]!r}")
        return 0
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=10)
            tail = "\n".join((out or "").splitlines()[-8:])
            print("--- proxy log tail ---\n" + tail)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
