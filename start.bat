@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist .venv (
    echo [1/2] 首次运行，创建虚拟环境并安装依赖...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -q -r requirements.txt
)

if not exist .env (
    echo 未找到 .env，已从模板生成
    copy .env.example .env >nul
)

echo.
echo   服务地址   http://127.0.0.1:8000
echo   接口文档   http://127.0.0.1:8000/docs
echo   按 Ctrl+C 停止
echo.

.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
