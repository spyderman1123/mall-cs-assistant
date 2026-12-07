"""Vercel 函数入口。

Vercel 的 Python runtime 会在 api/ 下找名为 app 的 ASGI/WSGI 对象。
项目本身的目录结构不动，这里只把仓库根目录加进 sys.path 再导入。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app  # noqa: E402,F401
