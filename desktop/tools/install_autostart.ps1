# 安装 / 卸载「随 Windows 登录静默启动 state_bridge」的启动项。
#
# 为什么要有这个脚本：交接时启动项 SeerPeakStateBridge.vbs 只存在于
# %APPDATA%\...\Startup，不在仓库里，而且里面写死了某一台机器的 python 路径。
# 换机器 / 升级 Python 之后服务会静默失效，页面表现为「保存不了、刷新不了巅峰池」。
#
# 用法（在仓库根）：
#   pwsh desktop\tools\install_autostart.ps1                  # 用当前能查到的 pythonw
#   pwsh desktop\tools\install_autostart.ps1 -PythonPath "C:\...\pythonw.exe"
#   pwsh desktop\tools\install_autostart.ps1 -Remove          # 删掉启动项
param(
  [string]$PythonPath = "",
  [switch]$Remove
)
$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)     # desktop\tools → 仓库根
$bridge = Join-Path $repo 'scripts\state_bridge.py'
$startup = [Environment]::GetFolderPath('Startup')
$vbs = Join-Path $startup 'SeerPeakStateBridge.vbs'

if ($Remove) {
  if (Test-Path -LiteralPath $vbs) {
    Remove-Item -LiteralPath $vbs -Force
    Write-Output "已删除启动项：$vbs"
  } else {
    Write-Output "没有启动项：$vbs"
  }
  exit 0
}

if (-not (Test-Path -LiteralPath $bridge)) { throw "找不到 $bridge，脚本要放在仓库的 desktop\tools\ 下" }

if (-not $PythonPath) {
  # 优先用 py launcher 指向的正式安装；PATH 上的 pythonw 可能是 IDE/沙箱的临时解释器
  $py = Get-Command py.exe -ErrorAction SilentlyContinue
  if ($py) {
    $exe = & $py.Source -3 -c "import sys;print(sys.executable)" 2>$null
    if ($exe) {
      $cand = Join-Path (Split-Path -Parent $exe.Trim()) 'pythonw.exe'
      if (Test-Path -LiteralPath $cand) { $PythonPath = $cand }
    }
  }
  if (-not $PythonPath) {
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { $PythonPath = $cmd.Source }
  }
}
if (-not $PythonPath -or -not (Test-Path -LiteralPath $PythonPath)) {
  throw "找不到 pythonw.exe：用 -PythonPath 指定（例如 (Get-Command pythonw).Source 的输出）"
}
if ($PythonPath -match 'sandbox_runtime|\\Temp\\|\\Windows\\Temp\\') {
  # 写进启动项的必须是长期存在的解释器，临时路径下次登录就没了
  throw "解析到临时/沙箱解释器：$PythonPath。请用 -PythonPath 指定正式安装的 pythonw.exe"
}

$content = @"
' SeerPeak fixed state bridge: starts silently at logon.
' 由 desktop\tools\install_autostart.ps1 生成；重装请重跑该脚本，不要手改。
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "$repo"
sh.Run """$PythonPath"" ""$bridge"" --no-open", 0, False
"@

# VBS 用 UTF-16 LE + BOM 保存：路径里出现中文时 WScript 也能正确解析
Set-Content -LiteralPath $vbs -Value $content -Encoding Unicode
Write-Output "已写入启动项：$vbs"
Write-Output "  pythonw = $PythonPath"
Write-Output "  bridge  = $bridge"
Write-Output "下次登录生效；现在想立即验证可先手动跑一次「打开页面.bat」。"
