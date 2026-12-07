"""全局配置：一个 dataclass + 一个极简 .env 解析，不引入 pydantic-settings。"""

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """只为省掉一个依赖。支持 KEY=VALUE、# 注释、可选引号。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    app_name: str = "商城智能客服"
    # 任何 OpenAI 兼容网关都能用：OpenAI / DeepSeek / 通义 / 智谱 / 豆包方舟
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    # 留空则自动退化成进程内存储，本地不用装 Redis 也能跑
    redis_url: str = os.getenv("REDIS_URL", "")
    # 接真实商城的地址；留空就用内置示例数据
    mall_api_base: str = os.getenv("MALL_API_BASE", "")
    mall_api_token: str = os.getenv("MALL_API_TOKEN", "")
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "12"))
    max_context_turns: int = int(os.getenv("MAX_CONTEXT_TURNS", "6"))
    retrieval_top_k: int = int(os.getenv("RETRIEVAL_TOP_K", "3"))
    cors_origins: tuple[str, ...] = tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()
    )
    knowledge_dir: Path = BASE_DIR / "data" / "knowledge"


settings = Settings()
