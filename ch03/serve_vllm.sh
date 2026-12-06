#!/usr/bin/env bash
# 第 3 章：在 GPU 机上起 vLLM 的 OpenAI 兼容服务。
# 模型档位按 12GB 显存选：Qwen3-4B 的 AWQ 4bit 量化权重约 2.5GB，
# 留出 KV cache 与运行时开销后仍在单卡 12GB 内。
# 用法：bash serve_vllm.sh   （前台运行，日志即终端输出）
set -euo pipefail
MODEL="${VLLM_MODEL:-Qwen/Qwen3-4B-AWQ}"
exec python -m vllm.entrypoints.openai.api_server \
  --model "$MODEL" \
  --host 0.0.0.0 --port 8000 \
  --gpu-memory-utilization "${GPU_MEM_UTIL:-0.85}" \
  --max-model-len "${MAX_MODEL_LEN:-4096}"
