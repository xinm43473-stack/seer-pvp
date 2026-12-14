@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 服务可能已经随 Windows 登录静默启动（启动项 SeerPeakStateBridge.vbs）。
rem 先在 8765-8774 里找一遍：找到就直接开页面，不要再起第二个服务进程。
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=0; foreach($i in 8765..8774){ try{ $r=Invoke-RestMethod ('http://127.0.0.1:'+$i+'/api/ping') -TimeoutSec 1; if($r.ok -and $r.version -eq 2){ $p=$i; break } }catch{} }; if($p){ Start-Process ('http://127.0.0.1:'+$p+'/references/spirit_synergy_view.html'); exit 0 } else { exit 1 }"
if not errorlevel 1 exit /b 0

python scripts\state_bridge.py
pause
