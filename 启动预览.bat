@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title 赛尔号巅峰图鉴 - 手机端预览

rem 项目根目录用 %~dp0 推导（bat 所在目录），不写死绝对路径；去掉结尾反斜杠避免引号转义。
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

rem Python 探测顺序：py -3 → python；都找不到时提示安装并退出，不写死个人绝对路径。
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY ( python --version >nul 2>&1 && set "PY=python" )
if not defined PY (
  echo 未找到 Python：请先安装 Python 3（勾选 Add python.exe to PATH），然后重新双击本脚本。
  pause
  exit /b 1
)

rem 单服务 state_bridge.py 同时提供手机端预览页与电脑端页面，读写同一份 seerdata；
rem 本脚本只打开手机端预览窗口，电脑端页面用「打开页面.bat」。
rem 服务已在运行就复用（8765 被占用时服务会顺延到 8766-8774，这里同范围扫一遍）。
set "PORT=0"
call :scanPort

if "%PORT%"=="0" (
  start "赛尔号目录服务" /min cmd /k "cd /d "%ROOT%" && %PY% scripts\state_bridge.py --no-open"
)

rem 等服务端口真正可访问后再打开页面（扫描 8765-8774，与「打开页面.bat」同口径）
for /l %%i in (1,1,30) do (
  if "!PORT!"=="0" call :scanPort
  if not "!PORT!"=="0" goto ready
  timeout /t 1 /nobreak >nul
)

echo 目录服务没有启动成功，请查看“赛尔号目录服务”窗口里的报错。
pause
exit /b 1

:ready
rem 只打开手机端预览（Chrome 手机尺寸窗口）；不再自动打开电脑端页面
set "MOBILE_URL=http://127.0.0.1:%PORT%/index.html?t=%RANDOM%%RANDOM%#/list"
set "PROFILE=%LOCALAPPDATA%\SeerPeakPreview"
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (
  start "" "%CHROME%" --user-data-dir="%PROFILE%" --no-first-run --no-default-browser-check --no-restore --disable-session-crashed-bubble --window-size=430,900 --app="%MOBILE_URL%"
) else (
  start "" "%MOBILE_URL%"
)
exit /b 0

rem 在 8765-8774 里探测正在运行的目录服务，命中则把端口写入 PORT；未命中 PORT=0。
:scanPort
for /f %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=0; foreach($i in 8765..8774){ try{ $r=Invoke-RestMethod ('http://127.0.0.1:'+$i+'/api/ping') -TimeoutSec 1; if($r.ok -and $r.version -ge 3){ $p=$i; break } }catch{} }; Write-Output $p"') do set "PORT=%%P"
goto :eof
