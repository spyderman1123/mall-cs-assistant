"""对话编排：检索 → 工具决策 → 流式生成 → 落库。

这一层是项目的「厚」的部分，也是面试最容易问的地方。顺序别调：
先检索再决策，模型才知道该不该查库存；工具结果要回填进 messages，
否则模型编数字。
"""

import json
from typing import AsyncIterator

from app.core.llm import LLMError, llm_client
from app.core.session import session_store
from app.services import tools
from app.services.retrieval import knowledge_index

SYSTEM_PROMPT = """你是「云杉家居」商城的在线客服助手。

回答规则：
1. 只根据【知识库】和【工具返回结果】回答，两者都没有的信息，直接说不知道并建议转人工，绝不编造。
2. 涉及价格、库存、订单状态时，必须先调用工具查，不许凭印象说。
3. 语气简洁、口语化，像真人客服，不要用「根据知识库」这类字眼。
4. 回答控制在 150 字以内，除非用户要求详细说明。
5. 只回答用户这一句问的问题。上一轮聊过的话题，除非用户主动追问，不要重复或续说。
6. 涉及退换政策、运费、时效、保修这类事实细节，如果【知识库】显示「本轮未检索到相关知识」，
   且工具也查不到，就回答「这个我帮您转人工确认一下」，禁止用你自己的常识推测。宁可不会，不可编。
7. 与商城购物无关的请求（写代码、闲聊、问别的行业的事），礼貌说明你只负责商品、订单、售后咨询就好，
   不要转人工，也不要顺着说。

【知识库】
{context}
"""


def _build_messages(history: list[dict], message: str, context: str) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(context=context)},
        *history,
        {"role": "user", "content": message},
    ]


async def answer_stream(session_id: str, message: str) -> AsyncIterator[dict]:
    history = await session_store.get_history(session_id)
    hits = knowledge_index.search(message)
    context = "\n\n".join(f"[{h.source}] {h.text}" for h in hits) or "（本轮未检索到相关知识）"

    messages = _build_messages(history, message, context)

    # 同一个文件命中多块时只保留一条引用，否则前端会挂出两个一模一样的标签
    citations: list[dict] = []
    seen_sources: set[str] = set()
    for hit in hits:
        citation = hit.to_citation()
        if citation["source"] in seen_sources:
            continue
        seen_sources.add(citation["source"])
        citations.append(citation)

    yield {"type": "meta", "session_id": session_id, "citations": citations}

    # 1) 让模型决定要不要查数据
    try:
        planned_calls = await llm_client.plan_tool_calls(messages, tools.TOOLS)
    except LLMError as exc:
        yield {"type": "error", "message": str(exc)}
        return

    # 2) 执行工具并把结果回填，模型才能基于真实数据说话
    if planned_calls:
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": c["id"], "type": "function", "function": c["function"]}
                    for c in planned_calls
                ],
            }
        )
        for call in planned_calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result = await tools.call_tool(name, args)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
            yield {"type": "tool", "name": name, "arguments": args, "result": result}

    # 3) 流式生成正文
    parts: list[str] = []
    try:
        async for piece in llm_client.stream_text(messages):
            parts.append(piece)
            yield {"type": "delta", "text": piece}
    except LLMError as exc:
        yield {"type": "error", "message": str(exc)}
        return

    answer = "".join(parts).strip()
    if answer:
        await session_store.append(session_id, "user", message)
        await session_store.append(session_id, "assistant", answer)

    yield {"type": "done", "length": len(answer)}
