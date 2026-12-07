"""知识库预处理脚本：看切块效果 + 手动验证检索。

用法：
    python scripts/ingest.py              # 打印切块结果
    python scripts/ingest.py 退货 运费     # 跑一次检索，看召回的是哪几块

接 pgvector 时在这里加一个 --write 分支：批量 embedding → 写入表 → 建 ivfflat 索引。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.retrieval import KnowledgeIndex  # noqa: E402


def main() -> None:
    index = KnowledgeIndex()
    count = index.load()
    print(f"知识块总数：{count}\n")

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        print(f"查询：{query}")
        for i, chunk in enumerate(index.search(query), 1):
            preview = chunk.text.replace("\n", " ")[:70]
            print(f"{i}. [{chunk.source}] {preview}…")
        return

    for i, chunk in enumerate(index.chunks, 1):
        preview = chunk.text.replace("\n", " ")[:60]
        print(f"{i:02d}. [{chunk.source}] {len(chunk.text):>3} 字 | {preview}…")


if __name__ == "__main__":
    main()
