"""应用装配：lifespan 里加载知识库、连 Redis；CORS 让本地 Vue dev server 能直连。"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.chat import router as chat_router
from app.config import BASE_DIR, settings
from app.core.llm import llm_client
from app.core.rate_limit import rate_limiter
from app.core.session import session_store
from app.schemas import HealthResponse
from app.services.retrieval import knowledge_index


@asynccontextmanager
async def lifespan(app: FastAPI):
    chunk_count = knowledge_index.load()
    await session_store.connect()
    if session_store.redis_enabled:
        rate_limiter.bind_redis(session_store.redis)

    print(
        f"[boot] {settings.app_name} 启动 | 知识块 {chunk_count} | "
        f"LLM {'已配置' if llm_client.enabled else 'mock 模式'} | "
        f"会话存储 {'Redis' if session_store.redis_enabled else '内存'}"
    )
    yield
    await session_store.close()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)

static_dir = BASE_DIR / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", include_in_schema=False)
async def index():
    demo = static_dir / "demo.html"
    if demo.exists():
        return FileResponse(demo)
    return {"msg": f"{settings.app_name} 已启动，接口文档见 /docs"}


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
async def health():
    return HealthResponse(
        status="ok",
        llm_enabled=llm_client.enabled,
        redis_enabled=session_store.redis_enabled,
        knowledge_chunks=len(knowledge_index.chunks),
    )
