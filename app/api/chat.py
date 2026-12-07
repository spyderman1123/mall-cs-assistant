"""HTTP 入口。SSE 用 StreamingResponse，不用 WebSocket。

选择理由（面试高频）：客服场景是「一问一答」，请求/响应形态比全双工更贴切；
SSE 走普通 HTTP，过网关、鉴权、CDN 都简单，断线浏览器会自动重连。
代价是单向，用户中途不能打断生成——需要打断就得上 WebSocket 或 AbortController。
"""

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.rate_limit import rate_limiter
from app.core.session import session_store
from app.schemas import ChatRequest
from app.services.chat_service import answer_stream

router = APIRouter(prefix="/api", tags=["chat"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _enforce_rate_limit(request: Request) -> tuple[JSONResponse | None, int]:
    """两个入口共用一个限流判定，别只保护流式接口——否则换个路径就能绕过。"""
    identity = request.client.host if request.client else "unknown"
    allowed, remaining = await rate_limiter.check(identity)
    if allowed:
        return None, remaining
    return (
        JSONResponse(
            status_code=429,
            content={"detail": "问得有点快，等一分钟再试～"},
            headers={"Retry-After": "30"},
        ),
        0,
    )


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request):
    limited, remaining = await _enforce_rate_limit(request)
    if limited is not None:
        return limited

    session_id = payload.session_id or session_store.new_id()

    async def event_gen():
        # open 事件先落地 session_id，前端后续轮次带上它才能延续上下文
        yield _sse("open", {"session_id": session_id})
        try:
            async for event in answer_stream(session_id, payload.message):
                yield _sse(event["type"], event)
        except Exception as exc:  # 流已经开始，只能用事件报错
            yield _sse("error", {"message": f"服务异常：{exc}"})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 关键：Nginx 下必须关缓冲，否则前端憋着不出字
            "X-RateLimit-Remaining": str(remaining),
        },
    )


@router.post("/chat")
async def chat_once(payload: ChatRequest, request: Request):
    """非流式版本，主要给 curl / 单元测试用。"""
    limited, _ = await _enforce_rate_limit(request)
    if limited is not None:
        return limited

    session_id = payload.session_id or session_store.new_id()
    parts: list[str] = []
    citations: list[dict] = []
    tools_used: list[dict] = []

    async for event in answer_stream(session_id, payload.message):
        if event["type"] == "delta":
            parts.append(event["text"])
        elif event["type"] == "meta":
            citations = event["citations"]
        elif event["type"] == "tool":
            tools_used.append({"name": event["name"], "arguments": event["arguments"]})
        elif event["type"] == "error":
            return JSONResponse(status_code=502, content={"detail": event["message"]})

    return {
        "session_id": session_id,
        "answer": "".join(parts),
        "citations": citations,
        "tools_used": tools_used,
    }
