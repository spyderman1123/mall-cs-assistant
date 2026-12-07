"""限流：固定窗口计数，Redis 优先，内存降级。

为什么是固定窗口而不是令牌桶：这个是防刷和控成本的兜底，不是精确的流量整形。
固定窗口实现只要一次 INCR，原子、便宜、好解释；代价是窗口边界可能放过 2 倍流量
（59 秒打满 + 下一秒再打满）。如果要严谨，换成滑动窗口（Redis ZSET 存时间戳）或令牌桶。

面试延伸：真正上线时按「用户 + IP」双维度限流，再叠加全局并发信号量，
否则一个人开十个号就能绕过去。
"""

import asyncio
import time

from app.config import settings


class RateLimiter:
    def __init__(self, cfg=settings):
        self.cfg = cfg
        self._redis = None
        self._counters: dict[str, tuple[int, int]] = {}
        self._lock = asyncio.Lock()

    def bind_redis(self, redis_client) -> None:
        """复用 session_store 的那条连接，少开一个连接池。"""
        self._redis = redis_client

    async def check(self, identity: str) -> tuple[bool, int]:
        """返回 (是否放行, 剩余额度)。"""
        limit = self.cfg.rate_limit_per_minute
        window = int(time.time() // 60)
        key = f"cs:rl:{identity}:{window}"

        if self._redis is not None:
            try:
                count = await self._redis.incr(key)
                if count == 1:
                    await self._redis.expire(key, 70)
                return count <= limit, max(0, limit - count)
            except Exception as exc:  # 限流器挂了不能拖垮主链路
                print(f"[rate-limit] Redis 异常，降级为内存计数：{exc}")
                self._redis = None

        async with self._lock:
            cur_window, cur_count = self._counters.get(identity, (window, 0))
            if cur_window != window:
                cur_count = 0
            cur_count += 1
            self._counters[identity] = (window, cur_count)

            if len(self._counters) > 10000:  # 防止长时间运行后无限增长
                self._counters = {
                    k: v for k, v in self._counters.items() if v[0] == window
                }

        return cur_count <= limit, max(0, limit - cur_count)


rate_limiter = RateLimiter()
