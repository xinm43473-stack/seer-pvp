# 构建 Windows 桌面版（onedir）：dist/desktop/SeerPeak.exe
# 用法: pwsh -File desktop/exe/build_exe.ps1 [-Icon <ico 路径>] [-Venv <pywebview+pyinstaller 的 venv 目录>]
#                                         [-WithAssets] [-CopyAssets]
#   默认「纯程序」：只带 references/spirit_synergy_view.html（数据已内联），不带素材。
#   素材有三种给法，页面都认：
#     · 什么都不做      → 图片走 CDN 兜底（要联网）
#     · -CopyAssets     → 把 assets/ 复制到 exe 旁边（SeerPeak\assets），程序仍是纯程序，可单独分发
#     · -WithAssets     → 把 assets/ 打进 _internal\app（单目录离线可用，但包会大 93MB）
#   也可以事后手动把 assets 文件夹丢到 exe 旁边，或设 SEERPEAK_ASSETS_DIR 指向任意目录。
param(
  [string]$Icon,
  [string]$Venv,
  [switch]$WithAssets,
  [switch]$CopyAssets
)
$ErrorActionPreference = 'Stop'
$proj = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$dist = Join-Path $proj 'dist\desktop'
$work = Join-Path $proj 'build\desktop'
$app  = Join-Path $work 'app'

# 工具链探测顺序（都不写死某一台机器的盘符）：
#   1. -Venv 参数            2. SEERPEAK_BUILD_VENV 环境变量
#   3. 项目内 / 项目父目录的 .buildtools\venv-exe
#   4. 历史绝对路径（兼容老机器，装了会提示一次）
$legacyVenv = @('D:\ruanjianmen\dabao\venv-exe', 'E:\seerskill\.buildtools\venv-exe')
$venvCandidates = @()
if ($Venv) { $venvCandidates += $Venv }
if ($env:SEERPEAK_BUILD_VENV) { $venvCandidates += $env:SEERPEAK_BUILD_VENV }
$venvCandidates += (Join-Path $proj '.buildtools\venv-exe')
$venvCandidates += (Join-Path (Split-Path -Parent $proj) '.buildtools\venv-exe')
$venvCandidates += $legacyVenv
$venv = $venvCandidates | Where-Object { Test-Path (Join-Path $_ 'Scripts\python.exe') } | Select-Object -First 1
if (-not $venv) { throw "缺少 venv（pywebview + pyinstaller）。用 -Venv 指定，或设 SEERPEAK_BUILD_VENV，或跑 desktop/tools/install_toolchain.ps1" }
if ($legacyVenv -contains $venv) {
  Write-Warning "[build] 用的是历史硬编码路径 $venv —— 建议改用 -Venv 或 SEERPEAK_BUILD_VENV，换机器就不用改脚本"
}
$py = Join-Path $venv 'Scripts\python.exe'

# 用户放在 exe 隔壁 systems\ 里的体系文件不能跟着产物一起删：先备份，构建完再放回。
# 构建中途失败时必须放回去 —— 以前是「先删 dist 再构建」，PyInstaller 一报错，
# 用户自己的体系 .json 就跟着旧产物一起没了（备份留在 TEMP 里没人知道）。
$keepSrc = Join-Path $dist 'SeerPeak\systems'
$keepTmp = Join-Path $env:TEMP ('SeerPeak-systems-' + [guid]::NewGuid().ToString('N'))
$backedUp = $false
$built = $false

function Restore-Systems {
  if (-not $backedUp) { return }
  if (Test-Path $keepTmp) {
    New-Item -ItemType Directory -Force -Path $keepSrc | Out-Null
    Copy-Item (Join-Path $keepTmp '*') $keepSrc -Recurse -Force -ErrorAction SilentlyContinue
    Write-Output "[build] 已把体系文件放回：$keepSrc"
  }
}

try {
  Write-Output "[build] 清理旧产物"
  if (Test-Path $keepSrc) {
    Copy-Item $keepSrc $keepTmp -Recurse -Force
    $backedUp = $true
    Write-Output "[build] 备份 systems：$((Get-ChildItem $keepTmp -Filter *.json).Count) 个文件 → $keepTmp"
  }
  if (Test-Path $dist) { Remove-Item $dist -Recurse -Force }
  if (Test-Path $work) { Remove-Item $work -Recurse -Force }
  New-Item -ItemType Directory -Force -Path (Join-Path $app 'references') | Out-Null

  Write-Output "[build] 复制前端产物"
  Copy-Item (Join-Path $proj 'references\spirit_synergy_view.html') (Join-Path $app 'references\spirit_synergy_view.html') -Force
  if ($WithAssets) {
    Write-Output "[build] 镜像 assets（增量）"
    robocopy (Join-Path $proj 'assets') (Join-Path $app 'assets') /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
  } else {
    # 纯程序：目录结构保持 app/references/... 不变，只是不放 assets/。
    # 页面里立绘/头像/属性图标都排了「本地 → CDN」兜底链，缺 assets 时自动走 CDN。
    Write-Output "[build] 纯程序：不带 assets/（图片走 CDN 兜底；需要离线看图请加 -WithAssets）"
  }

  if (-not $Icon) { $Icon = Join-Path $PSScriptRoot 'seerpeak.ico' }
  $pyiArgs = @('--noconfirm','--clean','--windowed','--onedir','--name','SeerPeak',
    '--distpath',$dist,'--workpath',(Join-Path $work 'pyi'),'--specpath',$work,
    '--paths',$PSScriptRoot,          # launcher.py 同目录的 dialogs.py 要能被静态分析找到
    '--add-data',"$app;app")
  if (Test-Path $Icon) { $pyiArgs += @('--icon',(Resolve-Path $Icon).Path); Write-Output "[build] icon: $((Resolve-Path $Icon).Path)" }
  else { Write-Warning "[build] icon not found: $Icon" }
  $pyiArgs += (Join-Path $PSScriptRoot 'launcher.py')
  Write-Output "[build] PyInstaller"
  & $py -m PyInstaller @pyiArgs
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed: $LASTEXITCODE" }

  $outDir = Join-Path $dist 'SeerPeak'
  $exe = Join-Path $outDir 'SeerPeak.exe'
  if (-not (Test-Path $exe)) { throw "构建结束但没找到 $exe" }
  # 图标：PyInstaller 的 --icon 只写 exe 资源；WebView2 后端不读 pywebview 的 icon 参数，
  # 窗口/任务栏图标就是 exe 资源里的那枚。这里当场验一次，别等用户发现是默认图标。
  Add-Type -AssemblyName System.Drawing
  $ico = [System.Drawing.Icon]::ExtractAssociatedIcon($exe)
  if ($ico -and $ico.Width -gt 0) { Write-Output ("[build] 图标已嵌入 exe（{0}x{1}）" -f $ico.Width, $ico.Height) }
  else { Write-Warning "[build] exe 里没读到图标，检查 --icon 与 $Icon" }
  # 文件导出/导入靠 launcher.py + dialogs.py（comdlg32/shell32 原生对话框）：
  # dialogs 没被打进包的话，导出/导入会直接报「当前系统不支持文件对话框」。
  $warn = Join-Path $work 'pyi\SeerPeak\warn-SeerPeak.txt'
  if (Test-Path $warn) {
    $miss = Select-String -Path $warn -Pattern 'dialogs' -SimpleMatch
    if ($miss) { Write-Warning "[build] warn 里提到 dialogs：$($miss.Line -join ' | ')" }
    else { Write-Output "[build] dialogs 已随包（无缺失告警）" }
  }
  # 体系文件夹：一个体系一个 .json，用户可以直接复制、备份、手动加文件
  $sysDir = Join-Path $outDir 'systems'
  New-Item -ItemType Directory -Force -Path $sysDir | Out-Null
  Restore-Systems
  $sysFiles = @(Get-ChildItem $sysDir -Filter *.json)
  Write-Output ("[build] 体系文件夹: {0}（{1} 个 .json）" -f $sysDir, $sysFiles.Count)
  if ($CopyAssets) {
    # 素材放 exe 旁边而不是打进包：程序本体仍是纯程序，素材文件夹可以单独拷走/更新
    $extAssets = Join-Path $outDir 'assets'
    Write-Output "[build] 复制素材到 exe 旁边: $extAssets"
    robocopy (Join-Path $proj 'assets') $extAssets /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy assets failed: $LASTEXITCODE" }
  }
  Write-Output ("[build] 完成: {0} ({1:N1} MB)" -f $exe, ((Get-ChildItem $outDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))
  $built = $true
}
catch {
  Restore-Systems
  if ($backedUp -and (Test-Path $keepTmp)) {
    Write-Warning "[build] 构建失败，体系文件备份仍留在：$keepTmp（可手动复制回 $keepSrc）"
  }
  throw
}
finally {
  # 只有构建成功、文件已经放回去之后才清临时备份；失败时留着，别把用户数据删掉
  if ($built -and (Test-Path $keepTmp)) { Remove-Item $keepTmp -Recurse -Force -ErrorAction SilentlyContinue }
}
