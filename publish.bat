@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   发布到 GitHub
echo ========================================
echo.

echo [1/3] 检查能否访问 GitHub...
curl.exe -s -o NUL --max-time 8 https://github.com
if errorlevel 1 (
    echo.
    echo   连不上 github.com
    echo   先开加速器，或者把电脑连到手机热点，再双击本文件。
    echo.
    pause
    exit /b 1
)
echo       可以访问
echo.

echo [2/3] 检查远程仓库...
git remote get-url origin >nul 2>&1
if errorlevel 1 (
    git remote add origin https://github.com/spyderman1123/mall-cs-assistant.git
    echo       已设置远程地址
) else (
    echo       已存在远程地址
)
echo.

echo [3/3] 推送...
git push -u origin main
if errorlevel 1 (
    echo.
    echo   推送失败。常见原因：
    echo     1. 仓库还没在 GitHub 上创建，或名字不是 mall-cs-assistant
    echo     2. 创建时勾选了 Add README，导致远程有提交、本地没有
    echo        解决：git pull --rebase origin main 后再推一次
    echo     3. 没有登录 GitHub 账号，按弹窗提示登录
    echo.
    pause
    exit /b 1
)

echo.
echo   完成，仓库地址：
echo   https://github.com/spyderman1123/mall-cs-assistant
echo.
pause