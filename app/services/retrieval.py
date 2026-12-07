"""知识库检索：先用纯 Python 的 TF-IDF 跑通，向量库留同一个接口。

这是一个刻意的取舍：第一阶段的目标是「整条链路能跑、能演示、能讲清楚」，
而不是一上来就上 pgvector。纯 Python 版本零依赖、可解释（能说清为什么召回这条），
等数据量上来了，把 KnowledgeIndex.search() 换成向量检索即可，上层代码不用动。

中文没有分词库怎么办：用字符二元组（bigram）代替词。粗但有效，而且不需要 jieba。
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.config import settings

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_LATIN_WORD = re.compile(r"[a-z0-9_]+")
_HEADING = re.compile(r"^#{1,6}\s*", re.MULTILINE)


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens: list[str] = list(_LATIN_WORD.findall(lowered))
    for run in _CJK_RUN.findall(lowered):
        if len(run) == 1:
            tokens.append(run)
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


@dataclass
class Chunk:
    source: str
    text: str
    tf: Counter = field(default_factory=Counter)

    def to_citation(self) -> dict:
        snippet = self.text.replace("\n", " ").strip()
        return {"source": self.source, "snippet": snippet[:120]}


def _split_chunks(text: str, max_len: int = 320) -> list[str]:
    """按空行切段，过长的段再硬切。

    标题不单独成块——否则「七天无理由退货」这种 7 字标题会变成一条独立知识，
    检索时抢走名额却没有任何信息量。做法是把它当下一段的标签拼上去。
    """
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    chunks: list[str] = []
    label = ""

    for block in blocks:
        if re.fullmatch(r"#{1,6}\s*[^\n]+", block):
            label = _HEADING.sub("", block).strip()
            continue

        body = f"{label}：{block}" if label else block
        label = ""
        while len(body) > max_len:
            chunks.append(body[:max_len])
            body = body[max_len:]
        if body:
            chunks.append(body)

    return chunks


class KnowledgeIndex:
    def __init__(self, knowledge_dir: Path | None = None):
        self.dir = knowledge_dir or settings.knowledge_dir
        self.chunks: list[Chunk] = []
        self._idf: dict[str, float] = {}
        self._mtime: float = 0.0

    def _files_mtime(self) -> float:
        if not self.dir.exists():
            return 0.0
        return max((p.stat().st_mtime for p in self.dir.glob("*.md")), default=0.0)

    def load(self) -> int:
        self.chunks = []
        if not self.dir.exists():
            return 0

        for path in sorted(self.dir.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            for piece in _split_chunks(text):
                self.chunks.append(Chunk(source=path.name, text=piece, tf=Counter(tokenize(piece))))

        total = len(self.chunks) or 1
        df: Counter = Counter()
        for chunk in self.chunks:
            df.update(set(chunk.tf))
        self._idf = {tok: math.log(1 + total / (1 + n)) for tok, n in df.items()}
        self._mtime = self._files_mtime()
        return len(self.chunks)

    def search(self, query: str, top_k: int | None = None) -> list[Chunk]:
        """换成向量检索时，保持这个签名不变即可。"""
        # 改完 md 不用重启：文件变了就重建索引。开发期省事，线上可以按需关掉。
        if self._files_mtime() > self._mtime:
            self.load()

        if not self.chunks:
            return []

        top_k = top_k or settings.retrieval_top_k
        query_tokens = set(tokenize(query))
        scored: list[tuple[float, Chunk]] = []

        for chunk in self.chunks:
            score = 0.0
            for tok in query_tokens:
                tf = chunk.tf.get(tok)
                if not tf:
                    continue
                score += (1 + math.log(tf)) * self._idf.get(tok, 1.0)
            if score > 0:
                scored.append((score / math.sqrt(sum(chunk.tf.values()) or 1), chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [chunk for _, chunk in scored[:top_k]]


knowledge_index = KnowledgeIndex()
