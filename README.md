# llmops-in-production

《LLM 应用上线与 LLMOps》配套源码。贯穿项目是第二部《生产级 RAG 与检索工程》的
设备知识库问答系统（语料在 `shared/corpus/`，评估集在 `shared/eval.jsonl`），
本仓库把这套系统接成对外服务并运营它：网关、推理部署、缓存、限流降级、
成本、可观测、评估门禁、版本治理、灰度、数据回流、安全、多环境与压测。

## 环境

- Python 3.12；主环境依赖见 `requirements.txt`（`pip freeze` 锁定）。
- 第 3 章 vLLM 单独环境，见 `requirements-vllm.txt`（GPU 机器上另建 venv）。
- 第 8 章 phoenix 演示单独环境：`pip install arize-phoenix==22.1.0`。
- 密钥只经环境变量注入，代码与配置里没有任何凭据：
  - `OPENROUTER_API_KEY`：云端模型（经 OpenRouter 调用）；
  - `LITELLM_MASTER_KEY`：本地网关的管理钥，示例值仅供本机演示；
  - `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`：第 1 章服务的可选生成后端
    （任意 OpenAI 兼容端点；不配置时服务以抽取式模式运行）。

## 按章运行

| 章 | 入口 | 说明 |
|---|---|---|
| ch01 | `python ch01/run_check.py` | 基线服务冒烟：/health + 评估集前 5 题 |
| ch02 | `python ch02/run_gateway.py` | LiteLLM proxy 双档位路由（需本地 Ollama 与 OPENROUTER_API_KEY） |
| ch03 | `bash ch03/serve_vllm.sh` 后 `python ch03/bench_requests.py` | vLLM OpenAI 兼容服务与连续批处理压测 |
| ch04 | `python ch04/run_stream_demo.py` | SSE 流式输出 + 信号量背压（超限 429） |
| ch05 | `python ch05/cache_demo.py` | 精确缓存 + 语义缓存命中演示 |
| ch06 | `python ch06/ratelimit_failover.py` | 令牌桶限流 + 三级降级链 |
| ch07 | `python ch07/cost_report.py` | 真实调用生成用量日志并按 user×model 聚合成本 |
| ch08 | `python ch08/observability_app.py`；`python ch08/phoenix_trace_demo.py` | OTel 埋点 + Prometheus 指标；phoenix 追踪演示 |
| ch09 | `python ch09/eval_gate.py` | deepeval 上线前评估（本地模型作裁判） |
| ch10 | `python ch10/prompt_registry.py` | 提示版本库、生效版本切换与审计日志 |
| ch11 | `python ch11/canary.py` | 用户哈希灰度分流 + 回滚开关 |
| ch12 | `python ch12/reflow.py` | 线上日志 → 待标注样本池（脱敏/分池/去重） |
| ch13 | `python ch13/security_demo.py` | 环境变量密钥口径 + guardrails 输出校验 + 审计 |
| ch14 | `python ch14/env_app.py`（`APP_ENV=dev/staging/prod`） | 三环境同构配置；`docker-compose.yml` 为 IaC 示例 |
| ch15 | `python ch15/load_test.py` | 对 ch04 服务的阶梯压测，产出 `load_results.json` |

`runs/` 保存各章的实跑日志（命令输出原文）。
