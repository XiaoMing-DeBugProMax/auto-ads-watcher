@echo off
chcp 936 >nul 2>&1
setlocal
title 亡灵天灾 - 自动看广告（免安装版）
cd /d "%~dp0"

rem ================================================================
rem  免安装版启动器：自带 Python 运行时
rem  不需要安装 Python，也不需要联网装依赖
rem  启动：双击本文件（会自动申请管理员权限）
rem  停止：F8 或 ESC
rem  出问题：双击「收集诊断信息.bat」，把生成的 zip 发给开发者
rem ================================================================

if not exist "%~dp0runtime\python.exe" (
    echo [错误] 找不到 runtime\python.exe
    echo         请把整个文件夹完整解压到硬盘后再运行，
    echo         不要在压缩包里直接双击。
    pause
    exit /b 1
)

if not exist "%~dp0auto_ads.py" (
    echo [错误] 找不到 auto_ads.py，请把本文件放回程序目录再运行。
    pause
    exit /b 1
)

rem ---- 自我提权：游戏进程是提权运行的，非管理员点不动 ----
net session >nul 2>&1
if errorlevel 1 (
    echo 正在申请管理员权限...
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -WorkingDirectory '%~dp0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -WorkingDirectory '%~dp0' -Verb RunAs"
    )
    exit /b
)

echo ================================================
echo  Auto watch ads - BACKGROUND mode (portable)
echo  Game window can be covered by other windows.
echo  Do NOT minimize it (minimized = not rendered).
echo  Clicks wait until you stop typing / using the mouse.
echo  Press F8 or ESC to stop.
echo  If anything goes wrong, run 收集诊断信息.bat
echo ================================================
"%~dp0runtime\python.exe" "%~dp0auto_ads.py" --bg %*
echo.
echo Finished. Press any key to close.
pause >nul
