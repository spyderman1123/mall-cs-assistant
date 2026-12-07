"""命令行提问工具：不打开浏览器也能测对话效果。

    python scripts/ask.py                       # 交互模式，自动保持上下文
    python scripts/ask.py "P1001 还有货吗"       # 只问一句

依赖本机已启动服务（start.bat）。改完 prompt 想快速对比效果时，用这个比点浏览器快。
"""

import json
import sys

import httpx

BASE_URL = "http://127.0.0.1:8000"


def ask(message: str, session_id: str | None = None) -> str | None:
    """发一轮，边收边打印，返回 session_id。"""
    payload = {"message": message, "session_id": session_id}
    citations: list[dict] = []
    tools: list[str] = []
    answer_parts: list[str] = []

    try:
        with httpx.Client(timeout=90.0) as client:
            with client.stream("POST", f"{BASE_URL}/api/chat/stream", json=payload) as resp:
                if resp.status_code == 429:
                    print("限流了，等一分钟再试～")
                    return session_id
                if resp.status_code != 200:
                    print(f"服务返回 {resp.status_code}：{resp.read().decode('utf-8', 'ignore')[:200]}")
                    return session_id

                event = "message"
                for line in resp.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    try:
                        data = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue

                    if event == "open":
                        session_id = data.get("session_id")
                    elif event == "meta":
                        citations = data.get("citations") or []
                    elif event == "tool":
                        tools.append(f"{data['name']}({json.dumps(data['arguments'], ensure_ascii=False)})")
                    elif event == "delta":
                        text = data.get("text", "")
                        answer_parts.append(text)
                        print(text, end="", flush=True)
                    elif event == "error":
                        print(f"\n[错误] {data.get('message')}")
    except httpx.ConnectError:
        print("连不上服务。先在另一个窗口运行 start.bat，再执行本脚本。")
        return session_id

    print()
    if tools:
        print(f"  ⚙ 工具调用：{' · '.join(tools)}")
    if citations:
        sources = " | ".join(f"{c['source']}" for c in citations)
        print(f"  📄 参考：{sources}")
    print()
    return session_id


def main() -> None:
    if len(sys.argv) > 1:
        ask(" ".join(sys.argv[1:]))
        return

    print("命令行客服（输入 exit 退出）\n")
    session_id = None
    while True:
        try:
            message = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见")
            break
        if not message:
            continue
        if message.lower() in {"exit", "quit", "q"}:
            print("再见")
            break
        print("客服：", end="", flush=True)
        session_id = ask(message, session_id)


if __name__ == "__main__":
    main()
