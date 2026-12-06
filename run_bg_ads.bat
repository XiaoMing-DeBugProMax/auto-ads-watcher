@echo off
chcp 936 >nul 2>&1
setlocal
title 亡灵天灾 - 自动看广告（后台模式）
cd /d "%~dp0"

rem ================================================================
rem  后台模式：游戏窗口可以被别的窗口盖住，照常跑
rem  启动：双击本文件（会自动申请管理员权限）
rem  停止：F8 或 ESC
rem  注意：不能最小化（最小化后不渲染，抓不到画面）
rem ================================================================

if not exist "%~dp0auto_ads.py" (
    echo [错误] 找不到 auto_ads.py，请把本文件放回脚本目录再运行。
    pause
    exit /b 1
)

rem ---- 自我提权：游戏进程是提权运行的，非管理员点不动 ----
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

rem ---- 选 Python：优先用项目内 .venv（不受 WorkBuddy 升级 / 路径变化影响）----
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" goto :env_ok

echo [env] First run: creating local venv (.venv), one time only...
set "BASE="
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "BASE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined BASE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "BASE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined BASE if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "BASE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined BASE if exist "C:\Python312\python.exe" set "BASE=C:\Python312\python.exe"
if not defined BASE (
    where py >nul 2>&1
    if not errorlevel 1 set "BASE=py -3"
)
if not defined BASE (
    where python >nul 2>&1
    if not errorlevel 1 set "BASE=python"
)
if not defined BASE (
    echo [ERROR] No Python 3.10+ found. Install Python first, then run this file again.
    pause
    exit /b 1
)

%BASE% -m venv "%~dp0.venv"
if errorlevel 1 (
    echo [ERROR] Failed to create .venv
    pause
    exit /b 1
)
set "PY=%~dp0.venv\Scripts\python.exe"

echo [env] Installing dependencies: numpy / pillow / windows-capture ...
"%PY%" -m pip install --disable-pip-version-check -q -i https://pypi.tuna.tsinghua.edu.cn/simple -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo [env] Mirror failed, retrying the default index...
    "%PY%" -m pip install --disable-pip-version-check -q -r "%~dp0requirements.txt"
)
"%PY%" -c "import numpy, PIL, windows_capture" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Dependency install failed. Check network, then delete .venv and retry.
    pause
    exit /b 1
)
echo [env] Done.

:env_ok

echo ================================================
echo  Auto watch ads - BACKGROUND mode
echo  Game window can be covered by other windows.
echo  Do NOT minimize it (minimized = not rendered).
echo  Clicks wait until you stop typing / using the mouse (user-avoid).
echo  If you keep using the PC it waits 20s, then clicks anyway (see --user-wait).
echo  Press F8 or ESC to stop.
echo ================================================
"%PY%" "%~dp0auto_ads.py" --bg %*
echo.
echo Finished. Press any key to close.
pause >nul
