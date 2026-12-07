"""会话存储：Redis 优先，没有就退化成进程内字典。

为什么要有这层抽象：本地跑 demo 不该被 Redis 绑架；上生产只改一个环境变量。
面试可以顺着问「多实例部署怎么办」——答案就在这层：进程内字典在多实例下会丢上下文，
所以线上必须 Redis，TTL 也要按业务定（这里 30 分钟）。
"""

import asyncio
import json
import time
import uuid

from app.config import settings


class SessionStore:
    TTL_SECONDS = 1800

    def __init__(self, cfg=settings):
        self.cfg = cfg
        self._redis = None
        self._memory: dict[str, tuple[float, list[dict]]] = {}
        self._lock = asyncio.Lock()

    @property
    def redis(self):
        """供限流器复用同一个连接池。"""
        return self._redis

    @property
    def redis_enabled(self) -> bool:
        return self._redis is not None

    async def connect(self) -> None:
        if not self.cfg.redis_url:
            return
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self.cfg.redis_url, decode_responses=True)
            await client.ping()
            self._redis = client
        except Exception as exc:  # 连不上就别硬撑，降级继续跑
            print(f"[session] Redis 不可用，降级为内存存储：{exc}")
            self._redis = None

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex

    async def get_history(self, session_id: str) -> list[dict]:
        if self._redis is not None:
            raw = await self._redis.get(self._key(session_id))
            return json.loads(raw) if raw else []

        async with self._lock:
            item = self._memory.get(session_id)
            if not item:
                return []
            expire_at, history = item
            if expire_at < time.time():
                self._memory.pop(session_id, None)
                return []
            return list(history)

    async def append(self, session_id: str, role: str, content: str) -> None:
        limit = self.cfg.max_context_turns * 2

        if self._redis is not None:
            key = self._key(session_id)
            history = await self.get_history(session_id)
            history.append({"role": role, "content": content})
            history = history[-limit:]
            await self._redis.set(key, json.dumps(history, ensure_ascii=False), ex=self.TTL_SECONDS)
            return

        async with self._lock:
            _, history = self._memory.get(session_id, (0.0, []))
            history = list(history)
            history.append({"role": role, "content": content})
            self._memory[session_id] = (time.time() + self.TTL_SECONDS, history[-limit:])

    @staticmethod
    def _key(session_id: str) -> str:
        return f"cs:session:{session_id}"


session_store = SessionStore()
