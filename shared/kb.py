"""贯穿项目共享模块：设备知识库的简化检索。

语料来自第二部《生产级 RAG 与检索工程》的贯穿语料（corpus/ 下三类文档），
这里只保留一个可读、可跑的轻量检索实现：字符二元组 + 词元重叠打分，
不引入向量库与嵌入模型——第三部的主题是把这套系统接成服务并运营，
检索本身不是本部的主角。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CORPUS_DIR = Path(__file__).parent / "corpus"


def tokenize(text: str) -> set[str]:
    """中文按字符二元组、英文与型号按词元切分，返回集合。"""
    text = text.lower()
    tokens: set[str] = set(re.findall(r"[a-z0-9][a-z0-9\-]*", text))
    han = re.findall(r"[\u4e00-\u9fff]", text)
    tokens.update("".join(han[i : i + 2]) for i in range(len(han) - 1))
    tokens.update(han)
    return tokens


class KnowledgeBase:
    def __init__(self, corpus_dir: Path = CORPUS_DIR):
        self.docs: list[dict] = []
        for md in sorted(corpus_dir.rglob("*.md")):
            text = md.read_text(encoding="utf-8")
            doc_id = md.stem
            self.docs.append(
                {"doc_id": doc_id, "text": text, "tokens": tokenize(text)}
            )

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        q = tokenize(query)
        scored = []
        for d in self.docs:
            overlap = len(q & d["tokens"])
            if overlap:
                scored.append((overlap, d))
        scored.sort(key=lambda x: -x[0])
        return [
            {"doc_id": d["doc_id"], "score": s, "text": d["text"]}
            for s, d in scored[:top_k]
        ]

    def answer(self, query: str) -> dict:
        """抽取式问答：在最佳文档中挑与问题重叠最高的句子作为答案。"""
        hits = self.search(query, top_k=1)
        if not hits:
            return {"answer": "知识库中没有检索到相关内容。", "sources": []}
        doc = hits[0]
        # 先按行滤掉标题与元数据行，再按句切分挑重叠最高的句子
        body_lines = [
            ln.strip()
            for ln in doc["text"].splitlines()
            if ln.strip() and not ln.lstrip().startswith("#") and "文档编号" not in ln
        ]
        sentences = re.split(r"(?<=[。；])", "\n".join(body_lines))
        q = tokenize(query)
        best, best_score = "", -1
        for s in sentences:
            s = s.strip()
            if len(s) < 8:
                continue
            score = len(q & tokenize(s))
            if score > best_score:
                best, best_score = s, score
        return {"answer": best, "sources": [doc["doc_id"]]}


_KB: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _KB
    if _KB is None:
        _KB = KnowledgeBase()
    return _KB


def load_eval(path: Path | None = None) -> list[dict]:
    path = path or (Path(__file__).parent / "eval.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if __name__ == "__main__":
    kb = get_kb()
    print(f"loaded {len(kb.docs)} docs")
    print(kb.answer("HY-K55 的润滑油更换周期是多少？"))
