"""第 14 章：按环境配置启动同一个服务。

三套环境配置同构（字段集合一致、仅取值不同），启动时先做结构校验：
字段缺失或多余都在启动期失败，而不是上线后才发现口径漂移。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml
from fastapi import FastAPI
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent))
from shared.kb import get_kb  # noqa: E402

HERE = Path(__file__).parent
EXPECTED_KEYS = {"service": {"port", "max_concurrent"}, "llm": {"base_url", "model"},
                 "cache": {"exact_ttl_s", "semantic_threshold"}, "limits": {"rate_per_user_per_min"}}


def load_config(env: str) -> dict:
    path = HERE / "environments" / env / "config.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    if set(cfg) != set(EXPECTED_KEYS):
        raise SystemExit(f"config structure drift in {env}: top-level keys {sorted(cfg)}")
    for section, keys in EXPECTED_KEYS.items():
        if set(cfg[section]) != keys:
            raise SystemExit(f"config structure drift in {env}.{section}: {sorted(cfg[section])}")
    return cfg


ENV = os.environ.get("APP_ENV", "dev")
CFG = load_config(ENV)
app = FastAPI(title=f"device-kb-{ENV}", version="1.0.0")


class AskRequest(BaseModel):
    question: str


@app.get("/health")
def health():
    return {"status": "ok", "env": ENV, "max_concurrent": CFG["service"]["max_concurrent"]}


@app.post("/ask")
def ask(req: AskRequest):
    result = get_kb().answer(req.question)
    return {"answer": result["answer"], "sources": result["sources"], "env": ENV}


if __name__ == "__main__":
    import uvicorn

    print(f"starting env={ENV} config={CFG}")
    uvicorn.run(app, host="0.0.0.0", port=CFG["service"]["port"])
