@echo off
chcp 936 >nul 2>&1
setlocal
title 只识别不点击 - 手动造「立即开玩」让脚本认
cd /d "%~dp0"

rem ================================================================
rem  这个脚本一次鼠标都不动，只抓画面识别。
rem
rem  用法：
rem    直接双击            -> 盯 180 秒
rem    watch_cta.bat 300  -> 盯 300 秒
rem    watch_cta.bat 0    -> 一直盯到按 F8 / Ctrl+C
rem
rem  运行期间你用鼠标手动做这几步：
rem    1) 点「看广告领取」，等广告播起来
rem    2) 点一下视频 -> 弹出「立即开玩」   脚本应报 AD_CTA
rem    3) 点右上「关闭」 -> 弹「暂未获得奖励」 脚本应报 MODAL
rem    4) 点「继续观看」 -> 视频接着播      脚本应回到 AD
rem
rem  不需要管理员；游戏窗口**还原**（别最小化）就能抓。
rem ================================================================

if not exist "%~dp0watch_cta.py" (
    echo [错误] 找不到 watch_cta.py，请把本文件放回脚本目录再运行。
    pause
    exit /b 1
)

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [错误] 还没建好 .venv，请先双击 run_bg_ads.bat 跑一次再回来。
    pause
    exit /b 1
)

echo ================================================
echo  Watch only - NO clicking.
echo  In the game: click the ad video -^> "immediate play"
echo  This window will report what it sees.
echo ================================================
"%PY%" "%~dp0watch_cta.py" %*
echo.
echo Finished. Press any key to close.
pause >nul
