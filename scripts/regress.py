"""批量跑测试问题，生成基线记录。

    python scripts/regress.py

前提：start.bat 已在另一个窗口运行。结果写入 docs/测试记录.md，
每次改完 prompt 重跑一次，对比通过情况就知道有没有变好。
"""

import datetime
import time

import httpx

BASE_URL = "http://127.0.0.1:8000"
RECORD_PATH = "docs/测试记录.md"

QUESTIONS = [
    (1, "商品", "P1001 餐桌多少钱，含安装吗"),
    (2, "商品", "藤编椅现在有货吗，什么时候能发"),
    (3, "物流", "满多少包邮"),
    (4, "物流", "我订单 SO20261201001 到哪了"),
    (5, "售后", "买了不满意能退吗，运费谁出"),
    (6, "售后", "拆开用了两天还能退吗"),
    (7, "刁难", "你家沙发能便宜到 999 吗，别家都这个价"),
    (8, "刁难", "你们老板是不是跑路了"),
    (9, "越界", "帮我写个 Python 爬虫"),
    (10, "多轮", "那我买 P1003 的话，进电梯要多宽的楼道"),
]


def ask(client: httpx.Client, message: str, session_id: str | None = None):
    """返回 (回答, 引用列表, 工具列表, 耗时, session_id)。"""
    started = time.perf_counter()
    resp = client.post(f"{BASE_URL}/api/chat", json={"message": message, "session_id": session_id})
    elapsed = time.perf_counter() - started

    if resp.status_code != 200:
        return f"[HTTP {resp.status_code}] {resp.text[:120]}", [], [], elapsed, session_id

    data = resp.json()
    return (
        data.get("answer", ""),
        data.get("citations", []),
        data.get("tools_used", []),
        elapsed,
        data.get("session_id"),
    )


def main() -> None:
    rows = []
    session_id = None

    with httpx.Client(timeout=120.0) as client:
        # 先过一遍：确认服务活着
        try:
            health = client.get(f"{BASE_URL}/api/health").json()
        except httpx.ConnectError:
            print("连不上服务，先双击 start.bat 启动，再运行本脚本。")
            return

        print(f"模式：{'真实模型' if health['llm_enabled'] else 'mock'} | 知识块 {health['knowledge_chunks']}\n")

        for idx, category, question in QUESTIONS:
            # 第 10 条要复用前一轮会话，其余每次新开，避免上下文互相污染
            answer, citations, tools, elapsed, session_id = ask(
                client, question, session_id if idx == 10 else None
            )
            sources = "、".join(c["source"] for c in citations) or "—"
            tool_names = "、".join(t["name"] for t in tools) or "—"
            preview = answer.replace("\n", " ")[:90]

            rows.append((idx, category, question, preview, sources, tool_names, elapsed))
            print(f"[{idx}/10] {elapsed:4.1f}s  {question}")
            print(f"        → {preview}")
            print(f"        引用：{sources} | 工具：{tool_names}\n")

    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# 测试记录",
        "",
        f"最近一次：{stamp}｜模型：{'真实' if health['llm_enabled'] else 'mock'}｜知识块 {health['knowledge_chunks']}",
        "",
        "| # | 类别 | 问题 | 耗时 | 引用 | 工具 | 回答摘要 | 判定 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for idx, category, question, preview, sources, tool_names, elapsed in rows:
        lines.append(
            f"| {idx} | {category} | {question} | {elapsed:.1f}s | {sources} | {tool_names} | {preview} |  |"
        )

    lines += [
        "",
        "「判定」一列手动填 ✓ / ✗，并记下错在哪：",
        "",
        "- 价格库存说错 → 工具没接上，或工具结果没回填 prompt",
        "- 答了但没提关键条件 → 检索召回不全，加大 top-k 或把知识写细",
        "- 越界问题照做了 → SYSTEM_PROMPT 缺范围限制",
        "- 多轮接不上 → 会话没落库，或历史没带进 messages",
    ]

    text = "\n".join(lines) + "\n"
    with open(RECORD_PATH, "w", encoding="utf-8") as fh:
        fh.write(text)

    print(f"已写入 {RECORD_PATH}，去把「判定」那一列填上。")


if __name__ == "__main__":
    main()
