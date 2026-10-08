#!/bin/bash
# Local model server for the agent side. FlashInfer JIT is avoided because the system nvcc (12.0) is older than torch's CUDA 13.
cd /home/bita/Misfit/study
export VLLM_USE_FLASHINFER_SAMPLER=0
exec .venv-llm/bin/vllm serve Qwen/Qwen3-4B-AWQ --served-model-name qwen3-4b \
  --max-model-len 24576 --gpu-memory-utilization 0.95 --max-num-seqs 8 \
  --enable-prefix-caching --attention-backend FLASH_ATTN \
  --enable-prompt-tokens-details --kv-cache-metrics \
  --port 8000 --host 127.0.0.1 "$@"
