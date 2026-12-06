@echo off
chcp 936 >nul 2>&1
setlocal enabledelayedexpansion
title 自动看广告 - 收集诊断信息
cd /d "%~dp0"

rem ================================================================
rem  一键收集诊断信息（不会点击游戏，只读取环境 + 最近日志 + 截图）
rem  跑完生成「诊断报告_日期时间.zip」，直接发给开发者即可
rem ================================================================

echo ================================================
echo  一键收集诊断信息
echo  本工具不会点击游戏，只读取环境信息
echo  完成后会生成一个 zip 文件，把它发给开发者
echo ================================================
echo.

set "TS="
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%i"
if "%TS%"=="" set "TS=unknown"

if not exist "%~dp0collect_diag.py" (
    set "MSG=缺少 collect_diag.py，解压不完整"
    goto :fallback
)
if not exist "%~dp0runtime\python.exe" (
    set "MSG=缺少 runtime\python.exe，解压不完整"
    goto :fallback
)

"%~dp0runtime\python.exe" "%~dp0collect_diag.py"
if errorlevel 1 (
    set "MSG=诊断脚本自身运行失败（见上方红色报错）"
    goto :fallback
)

echo.
echo 完成。按任意键关闭。
pause >nul
exit /b 0

:fallback
echo.
echo [诊断脚本没能正常运行] %MSG%
echo 改为收集基础信息（systeminfo / 进程 / 日志 / 截图）...
set "OUT=%~dp0diag_raw_%TS%"
if not exist "%OUT%" mkdir "%OUT%"
> "%OUT%\说明.txt" echo 诊断脚本未能运行：%MSG%
>>"%OUT%\说明.txt" echo 生成时间：%DATE% %TIME%
>>"%OUT%\说明.txt" echo 程序目录：%~dp0
>>"%OUT%\说明.txt" echo.
>>"%OUT%\说明.txt" echo ==== 程序目录清单 ====
>>"%OUT%\说明.txt" dir /b "%~dp0"
>>"%OUT%\说明.txt" echo.
>>"%OUT%\说明.txt" echo ==== runtime 清单 ====
>>"%OUT%\说明.txt" dir /b "%~dp0runtime"
>>"%OUT%\说明.txt" echo.
>>"%OUT%\说明.txt" echo ==== 提权检查 ====
>>"%OUT%\说明.txt" net session

systeminfo > "%OUT%\systeminfo.txt" 2>&1
tasklist > "%OUT%\tasklist.txt" 2>&1
if exist "%~dp0logs" xcopy "%~dp0logs" "%OUT%\logs" /E /I /Q /Y >nul 2>&1
if exist "%~dp0shots" xcopy "%~dp0shots" "%OUT%\shots" /E /I /Q /Y >nul 2>&1

pushd "%OUT%"
powershell -NoProfile -Command "Compress-Archive -Path * -DestinationPath ..\diag_raw_%TS%.zip -Force" >nul 2>&1
popd

if exist "%~dp0diag_raw_%TS%.zip" (
    echo 已生成诊断包：%~dp0diag_raw_%TS%.zip
    explorer /select,"%~dp0diag_raw_%TS%.zip"
) else (
    echo 打包失败，请直接把这个文件夹压缩后发送：
    echo   %OUT%
)
echo.
echo 按任意键关闭。
pause >nul
exit /b 0
