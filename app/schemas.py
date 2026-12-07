"""请求 / 响应的数据结构。"""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000, description="用户这一轮说的话")
    session_id: str | None = Field(default=None, description="不传则视为新会话")


class Citation(BaseModel):
    source: str
    snippet: str


class HealthResponse(BaseModel):
    status: str
    llm_enabled: bool
    redis_enabled: bool
    knowledge_chunks: int
