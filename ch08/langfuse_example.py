"""第 8 章配置式示例（未实跑）：Langfuse 接入口径。

Langfuse 自托管需要 Postgres + 多组件，演示规模下本章实跑用 phoenix
完成追踪演示（见 phoenix_trace_demo.py 与事实表）。这里保留 Langfuse
的接入形态：SDK 初始化只认环境变量，业务代码用装饰器/上下文管理器
打点——与 phoenix/OTel 的埋点位置一一对应，切换后端不动业务代码。

    pip install langfuse==5.3.0
    export LANGFUSE_HOST=http://localhost:3000
    export LANGFUSE_PUBLIC_KEY=...   # 经密钥管理注入，见第 13 章
    export LANGFUSE_SECRET_KEY=...
"""
from __future__ import annotations

import os


def build_langfuse_client():
    """按环境变量构造 Langfuse 客户端；未配置时返回 None（服务降级为无追踪）。"""
    if not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        return None
    from langfuse import Langfuse

    return Langfuse(
        public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
        secret_key=os.environ["LANGFUSE_SECRET_KEY"],
        host=os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com"),
    )


def traced_ask(client, question: str, answer_fn):
    """一次问答对应一条 trace，检索与生成各一个 span。"""
    if client is None:
        return answer_fn(question)
    with client.start_as_current_observation(as_type="span", name="kb.ask", input=question) as span:
        result = answer_fn(question)
        span.update(output=result)
        return result
