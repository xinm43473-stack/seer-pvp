@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 服务可能已经随 Windows 登录静默启动（启动项 SeerPeakStateBridge.vbs）。
rem 先在 8765-8774 里找一遍：找到就直接开页面，不要再起第二个服务进程。
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=0; foreach($i in 8765..8774){ try{ $r=Invoke-RestMethod ('http://127.0.0.1:'+$i+'/api/ping') -TimeoutSec 1; if($r.ok -and $r.version -ge 3){ $p=$i; break } }catch{} }; if($p){ Start-Process ('http://127.0.0.1:'+$p+'/seerdata/spirit_synergy_view.html'); exit 0 } else { exit 1 }"
if not errorlevel 1 exit /b 0

rem Python 探测顺序：py -3 → python；都找不到时提示安装并退出，不写死个人绝对路径。
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY ( python --version >nul 2>&1 && set "PY=python" )
if not defined PY (
  echo 未找到 Python：请先安装 Python 3（勾选 Add python.exe to PATH），然后重新双击本脚本。
  pause
  exit /b 1
)
%PY% scripts\state_bridge.py
pause
