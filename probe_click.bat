@echo off
chcp 936 >nul 2>&1
setlocal
title 后台点击验证（只切换标签页，零风险）
cd /d "%~dp0"

rem ================================================================
rem  验证「投递鼠标消息」到底能不能点动游戏。
rem  点的是商店页顶部的「罪证兑换」标签 —— 只是换一页商品，
rem  不消耗看广告次数、不改变任何游戏状态，跑完自动切回「黑货」。
rem  启动：双击本文件（会自动申请管理员权限）
rem ================================================================

if not exist "%~dp0probe_click.py" (
    echo [错误] 找不到 probe_click.py，请把本文件放回脚本目录再运行。
    pause
    exit /b 1
)

rem ---- 自我提权：游戏是 High 完整性，不提权投递一律 err=5 ----
net session >nul 2>&1
if errorlevel 1 (
    echo Requesting administrator privileges...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -WorkingDirectory '%~dp0' -Verb RunAs"
    exit /b
)

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo ================================================
echo  Background click test - only switches a TAB
echo  Please keep the game on the SHOP page.
echo ================================================
echo.
"%PY%" "%~dp0probe_click.py" %*
echo.
echo Finished. Press any key to close.
pause >nul
