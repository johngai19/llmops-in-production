# 第 17 章案例 电商客服问答系统

运行环境 Python 3.12，仅用标准库，无第三方依赖。

运行方式

```bash
python3 service.py
```

可选环境变量 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL、CACHE_TTL_S、BUCKET_CAPACITY、BUCKET_RATE、CANARY_PCT、ROLLBACK。未配置 LLM_BASE_URL 时使用内置知识库的抽取式回答路径；配置后经 OpenAI 兼容端点生成，生成失败自动降级为抽取式回答。退出码 0 表示评估门禁通过。
