# 构建 Windows 桌面版（onedir）：dist/desktop/SeerPeak.exe
# 用法: pwsh -File desktop/exe/build_exe.ps1 [-Icon <ico 路径>] [-Venv <pywebview+pyinstaller 的 venv 目录>]
#                                         [-WithAssets] [-CopyAssets]
#   默认「纯程序」：只带 seerdata/spirit_synergy_view.html（数据已内联），不带素材。
#   素材唯一真源在工程根 assets\seerapi（电脑端与手机端共用同一份文件）。
#   素材有三种给法，页面都认：
#     · 什么都不做      → 图片走 CDN 兜底（要联网）
#     · -CopyAssets     → 把共享素材复制到 exe 旁边（SeerPeak\assets\seerapi），程序仍是纯程序，可单独分发
#     · -WithAssets     → 把共享素材打进 _internal\app\assets\seerapi（单目录离线可用，但包会大 ~93MB）
#   也可以事后手动把 assets\seerapi 文件夹丢到 exe 旁边，或设 SEERPEAK_ASSETS_DIR 指向共享素材目录。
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
$sharedSeerapi = Join-Path $proj 'assets\seerapi'

# 工具链探测顺序（都不写死某一台机器的盘符）：
#   1. -Venv 参数            2. SEERPEAK_BUILD_VENV 环境变量
#   3. 项目内 / 项目父目录的 .buildtools\venv-exe
$venvCandidates = @()
if ($Venv) { $venvCandidates += $Venv }
if ($env:SEERPEAK_BUILD_VENV) { $venvCandidates += $env:SEERPEAK_BUILD_VENV }
$venvCandidates += (Join-Path $proj '.buildtools\venv-exe')
$venvCandidates += (Join-Path (Split-Path -Parent $proj) '.buildtools\venv-exe')
$venv = $venvCandidates | Where-Object { Test-Path (Join-Path $_ 'Scripts\python.exe') } | Select-Object -First 1
if (-not $venv) { throw "缺少 venv（pywebview + pyinstaller）。用 -Venv 指定，或设 SEERPEAK_BUILD_VENV，或跑 desktop/tools/install_toolchain.ps1" }
$py = Join-Path $venv 'Scripts\python.exe'

# 用户放在 exe 隔壁的数据目录不能跟着产物一起删：先备份，构建完再放回。
# 构建中途失败时必须放回去 —— 以前是「先删 dist 再构建」，PyInstaller 一报错，
# 用户自己的体系 .json 就跟着旧产物一起没了（备份留在 TEMP 里没人知道）。
# 2026-12-11：以前只保 systems，结果阵容（lineups\）和页面状态（state\）每次重打包都被清掉，
# 用户打开新包只看到 5 套空阵容。现在三个目录一起保。
$keepDirs = @('systems', 'lineups', 'state')
$keepTmp = Join-Path $env:TEMP ('SeerPeak-userdata-' + [guid]::NewGuid().ToString('N'))
$backedUp = @()
$built = $false

function Restore-UserData {
  if (-not $backedUp.Count) { return }
  foreach ($name in $backedUp) {
    $src = Join-Path $keepTmp $name
    if (-not (Test-Path $src)) { continue }
    $dst = Join-Path (Join-Path $dist 'SeerPeak') $name
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item (Join-Path $src '*') $dst -Recurse -Force -ErrorAction SilentlyContinue
    Write-Output "[build] 已把 $name 放回：$dst"
  }
}

# 删目录并确认真的删掉了。Remove-Item 遇到被占用的文件会留下残骸（-ErrorAction SilentlyContinue
# 更是静默），旧产物里的 _internal\app\assets 就会混进新包 —— 2026-12-06 实际踩到过一次。
function Remove-Tree([string]$Path) {
  if (-not (Test-Path $Path)) { return }
  Remove-Item $Path -Recurse -Force -ErrorAction SilentlyContinue
  if (Test-Path $Path) { cmd /c "rmdir /s /q `"$Path`"" 2>&1 | Out-Null }
  if (Test-Path $Path) {
    throw "清不掉旧产物：$Path（有文件被占用，先关掉正在运行的 SeerPeak 再打包）"
  }
}

try {
  Write-Output "[build] 清理旧产物"
  foreach ($name in $keepDirs) {
    $src = Join-Path $dist "SeerPeak\$name"
    if (-not (Test-Path $src)) { continue }
    New-Item -ItemType Directory -Force -Path $keepTmp | Out-Null
    Copy-Item $src (Join-Path $keepTmp $name) -Recurse -Force
    $backedUp += $name
    $n = @(Get-ChildItem (Join-Path $keepTmp $name) -Filter *.json -Recurse -ErrorAction SilentlyContinue).Count
    Write-Output "[build] 备份 $name：$n 个 .json → $keepTmp"
  }
  Remove-Tree $dist
  Remove-Tree $work
  New-Item -ItemType Directory -Force -Path (Join-Path $app 'seerdata') | Out-Null

  Write-Output "[build] 链接前端产物（硬链接，避免再复制 13 MB）"
  $srcPage = Join-Path $proj 'seerdata\spirit_synergy_view.html'
  $dstPage = Join-Path $app 'seerdata\spirit_synergy_view.html'
  try {
    New-Item -ItemType HardLink -Path $dstPage -Target $srcPage -Force | Out-Null
  } catch {
    Write-Output "[build] 硬链接不可用，回退复制"
    Copy-Item $srcPage $dstPage -Force
  }
  # editor_schema.json 是桌面 EXE / 网页 / 手机三端统一的覆盖层字段白名单来源（体积很小，纯程序包也带）
  $schemaDir = Join-Path $app 'seerdata\catalog'
  New-Item -ItemType Directory -Force -Path $schemaDir | Out-Null
  Copy-Item (Join-Path $proj 'seerdata\catalog\editor_schema.json') (Join-Path $schemaDir 'editor_schema.json') -Force
  if ($WithAssets) {
    if (-not (Test-Path $sharedSeerapi)) { throw "缺少共享素材目录：$sharedSeerapi" }
    Write-Output "[build] 镜像共享素材（来自工程根 assets\seerapi）"
    robocopy $sharedSeerapi (Join-Path $app 'assets\seerapi') /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
  } else {
    # 纯程序：目录结构保持 app/seerdata/... 不变，只是不放 assets/。
    # 页面里立绘/头像/属性图标都排了「本地 → CDN」兜底链，缺 assets 时自动走 CDN。
    Write-Output "[build] 纯程序：不带 assets/（图片走 CDN 兜底；需要离线看图请加 -WithAssets）"
  }

  if (-not $Icon) { $Icon = Join-Path $PSScriptRoot 'seerpeak.ico' }
  $pyiArgs = @('--noconfirm','--clean','--windowed','--onedir','--name','SeerPeak',
    '--distpath',$dist,'--workpath',(Join-Path $work 'pyi'),'--specpath',$work,
    '--paths',$PSScriptRoot,          # launcher.py 同目录的 dialogs.py 要能被静态分析找到
    '--paths',(Join-Path $proj 'scripts'),  # launcher.py 的 refresh_peak 会 import official_peak.py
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
  # PyInstaller 会把 --add-data 的页面复制进产物。把这份 13 MB 复制品换回
  # 指向源页面的硬链接，避免 build/dist/源 三份数据各占一份磁盘。
  $innerPage = Join-Path $outDir '_internal\app\seerdata\spirit_synergy_view.html'
  if (Test-Path $innerPage) {
    $innerTmp = $innerPage + '.linktmp'
    try {
      Remove-Item $innerTmp -Force -ErrorAction SilentlyContinue
      New-Item -ItemType HardLink -Path $innerTmp -Target $srcPage -Force | Out-Null
      Move-Item $innerTmp $innerPage -Force
      Write-Output "[build] 产物页面已改为硬链接"
    } catch {
      Remove-Item $innerTmp -Force -ErrorAction SilentlyContinue
      Write-Output "[build] 产物页面保留复制（硬链接不可用）"
    }
  }
  # .NET 配置：允许加载带下载标记（Zone.Identifier）的程序集。
  # 用户从网盘/聊天工具下载解压后，_internal 里每个文件都会带这个标记，.NET Framework 默认拒绝加载，
  # 结果就是 Python.Runtime.dll 解析失败、窗口起不来。launcher 启动时也会自建这份配置，这里先放好。
  $cfg = Join-Path $outDir 'SeerPeak.exe.config'
  @'
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <!-- 允许加载带下载标记（Zone.Identifier）的程序集，否则解压后的包起不来窗口 -->
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
'@ | Set-Content -Path $cfg -Encoding UTF8
  Write-Output "[build] .NET 配置: $cfg"
  # 产物里到底带不带素材，必须和开关一致：旧产物残留过 _internal\app\assets（93MB），
  # 让「纯程序」包变成 132MB 还以为打对了。
  $innerAssets = Join-Path $outDir '_internal\app\assets'
  if ($WithAssets -and -not (Test-Path $innerAssets)) {
    throw "指定了 -WithAssets 但产物里没有 $innerAssets"
  }
  if (-not $WithAssets -and (Test-Path $innerAssets)) {
    throw "纯程序包里混进了素材：$innerAssets（旧产物没清干净，重跑一次）"
  }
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
    $miss = Select-String -Path $warn -Pattern 'dialogs|official_peak' -SimpleMatch
    if ($miss) { Write-Warning "[build] warn 里提到 dialogs/official_peak：$($miss.Line -join ' | ')" }
    else { Write-Output "[build] dialogs 与 official_peak 已随包（无缺失告警）" }
  }
  # 用户数据目录：一个体系/一个阵容一个 .json，用户可以直接复制、备份、手动加文件
  $sysDir = Join-Path $outDir 'systems'
  New-Item -ItemType Directory -Force -Path $sysDir | Out-Null
  Restore-UserData
  $sysFiles = @(Get-ChildItem $sysDir -Filter *.json)
  Write-Output ("[build] 体系文件夹: {0}（{1} 个 .json）" -f $sysDir, $sysFiles.Count)
  # 阵容：包里没有就从项目 seerdata\lineups 移过来（开发模式与打包版是同一套文件结构）。
  # 已经在包里改过的阵容不会被覆盖 —— 只有整个目录缺失/为空才补。
  $lineupDir = Join-Path $outDir 'lineups'
  $haveLineups = @(Get-ChildItem $lineupDir -Filter *.json -ErrorAction SilentlyContinue).Count
  if ($haveLineups -eq 0) {
    $projLineups = Join-Path $proj 'seerdata\lineups'
    $srcLineups = @(Get-ChildItem $projLineups -Filter *.json -ErrorAction SilentlyContinue)
    if ($srcLineups.Count) {
      New-Item -ItemType Directory -Force -Path $lineupDir | Out-Null
      Copy-Item (Join-Path $projLineups '*.json') $lineupDir -Force
      Write-Output ("[build] 阵容文件已从项目移入: {0}（{1} 个 .json）" -f $lineupDir, @(Get-ChildItem $lineupDir -Filter *.json).Count)
    } else {
      Write-Warning "[build] 项目 seerdata\lineups 里也没有阵容文件，包里将没有阵容文件"
    }
  } else {
    Write-Output ("[build] 阵容文件夹: {0}（{1} 个 .json，沿用包里已有的）" -f $lineupDir, $haveLineups)
  }
  if ($CopyAssets) {
    # 素材放 exe 旁边而不是打进包：程序本体仍是纯程序，素材文件夹可以单独拷走/更新
    if (-not (Test-Path $sharedSeerapi)) { throw "缺少共享素材目录：$sharedSeerapi" }
    $extAssets = Join-Path $outDir 'assets\seerapi'
    Write-Output "[build] 复制共享素材到 exe 旁边: $extAssets"
    robocopy $sharedSeerapi $extAssets /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy assets failed: $LASTEXITCODE" }
  }
  Write-Output ("[build] 完成: {0} ({1:N1} MB)" -f $exe, ((Get-ChildItem $outDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))
  $built = $true
}
catch {
  Restore-UserData
  if ($backedUp.Count -and (Test-Path $keepTmp)) {
    Write-Warning "[build] 构建失败，用户数据备份仍留在：$keepTmp（可手动复制回 $dist\SeerPeak\）"
  }
  throw
}
finally {
  # 只有构建成功、文件已经放回去之后才清临时备份；失败时留着，别把用户数据删掉
  if ($built -and (Test-Path $keepTmp)) { Remove-Item $keepTmp -Recurse -Force -ErrorAction SilentlyContinue }
}
