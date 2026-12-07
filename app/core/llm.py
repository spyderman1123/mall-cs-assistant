"""LLM 客户端：两种调用方式 + 一个降级模式。

设计取舍（面试会问，先写在这里）：
1. 工具决策用非流式请求，正文生成用流式请求。两段式，代码可读，代价是多一次往返。
   如果追求首字延迟，可以改成「一次流式 + 边收边累积 tool_calls 增量」，复杂度会明显上升。
2. 没配 API Key 时自动走 mock，本地零成本跑通全链路（前端、SSE、限流、会话都能验）。
"""

import asyncio
import json
from typing import AsyncIterator

import httpx

from app.config import settings


class LLMError(RuntimeError):
    """上游模型出错。调用方统一转成 SSE 的 error 事件，不让协程裸崩。"""


class LLMClient:
    def __init__(self, cfg=settings):
        self.cfg = cfg

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.llm_api_key)

    @property
    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.cfg.llm_api_key}",
            "Content-Type": "application/json",
        }

    @property
    def _url(self) -> str:
        return f"{self.cfg.llm_base_url.rstrip('/')}/chat/completions"

    async def plan_tool_calls(self, messages: list[dict], tools: list[dict]) -> list[dict]:
        """非流式：只判断这一轮要不要查商品 / 查订单，返回 tool_calls。"""
        if not self.enabled or not tools:
            return []

        payload = {
            "model": self.cfg.llm_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(self._url, headers=self._headers, json=payload)
            if resp.status_code >= 400:
                raise LLMError(f"工具决策请求失败 {resp.status_code}: {resp.text[:200]}")
            data = resp.json()

        message = data["choices"][0]["message"]
        return message.get("tool_calls") or []

    async def stream_text(self, messages: list[dict]) -> AsyncIterator[str]:
        """流式：逐 token 产出正文增量。"""
        if not self.enabled:
            async for chunk in self._mock_stream(messages):
                yield chunk
            return

        payload = {
            "model": self.cfg.llm_model,
            "messages": messages,
            "stream": True,
            "temperature": 0.3,
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream("POST", self._url, headers=self._headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "ignore")
                    raise LLMError(f"流式请求失败 {resp.status_code}: {body[:200]}")

                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if not chunk or chunk == "[DONE]":
                        if chunk == "[DONE]":
                            break
                        continue
                    try:
                        obj = json.loads(chunk)
                    except json.JSONDecodeError:
                        continue
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if text:
                        yield text

    async def _mock_stream(self, messages: list[dict]) -> AsyncIterator[str]:
        """没配 Key 的兜底：让整条链路能跑通，输出会明确标注是 mock。"""
        question = ""
        for msg in reversed(messages):
            if msg["role"] == "user":
                question = msg["content"]
                break

        answer = (
            f"【mock 模式】没有检测到 LLM_API_KEY，这是占位回复。\n"
            f"你问的是：{question}\n"
            f"配置好 .env 里的 LLM_API_KEY 和 LLM_BASE_URL 后，这里会换成真实模型的流式回答。"
        )
        for i in range(0, len(answer), 6):
            await asyncio.sleep(0.02)
            yield answer[i : i + 6]


llm_client = LLMClient()
