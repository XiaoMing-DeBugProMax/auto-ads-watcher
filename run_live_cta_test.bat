@echo off
chcp 936 >nul 2>&1
setlocal
title 广告「立即开玩」落地态 - 实机全自动测试
cd /d "%~dp0"

rem ================================================================
rem  一键全自动跑一轮：关闭尾页 -> 看广告领取 -> 等广告播起 ->
rem  故意点视频造出「立即开玩」落地态 -> 点右上「关闭」-> 弹了
rem  「暂未获得奖励」就点「继续观看」-> 看视频有没有接着播 ->
rem  等广告播完 -> 点关闭收奖励 -> 回商店页。
rem
rem  用法：
rem    直接双击            -> 真跑一轮（会消耗 1 次今日广告机会）
rem    run_live_cta_test.bat dry -> 只检查"能不能点"和当前状态，不点任何东西
rem
rem  前提：游戏窗口**还原**（别最小化），运行期间别把鼠标按在别处。
rem  说明：管理员启动后，脚本用「静默点击」，不会把你正在用的窗口抢到前台。
rem ================================================================

if not exist "%~dp0live_cta_test.py" (
    echo [错误] 找不到 live_cta_test.py，请把本文件放回脚本目录再运行。
    pause
    exit /b 1
)

net session >nul 2>&1
if errorlevel 1 (
    echo Requesting administrator privileges...
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -WorkingDirectory '%~dp0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -WorkingDirectory '%~dp0' -Verb RunAs"
    )
    exit /b
)

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [错误] 还没建好 .venv，请先双击 run_bg_ads.bat 跑一次再回来。
    pause
    exit /b 1
)

rem  dry 只是一个检查开关，转成 --dry
set "ARG="
if /i "%~1"=="dry" set "ARG=--dry"

echo ================================================
echo  Live test: how to exit the "immediate play" ad page
echo  Keep the game window RESTORED (not minimized).
echo  This will consume ONE ad view today.
echo ================================================
"%PY%" "%~dp0live_cta_test.py" %ARG%
echo.
echo Finished. Press any key to close.
pause >nul
