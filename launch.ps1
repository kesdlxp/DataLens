# DataLens 一键启动器（Windows）
#
# 用途：双击 启动DataLens.bat 时，自动找一个装了依赖的 Python，
#       检查项目文件，然后打开 DataLens。也可直接运行本脚本：
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File launch.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File launch.ps1 -Check
#   powershell -NoProfile -ExecutionPolicy Bypass -File launch.ps1 -Quiet
#   powershell -NoProfile -ExecutionPolicy Bypass -File launch.ps1 "D:\数据\销售.csv"
#
# 参数：
#   -Check   只体检：找 Python、验证依赖与项目导入，不启动界面（可自动化调用）
#   -Quiet   用 pythonw 在后台启动，不留控制台窗口
#   其余参数 视为要打开的数据文件或目录（也可以把文件直接拖到 bat 上）

param(
    [switch]$Check,
    [switch]$Quiet,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$TargetArgs
)

$ErrorActionPreference = 'Stop'
$Root = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
Set-Location -LiteralPath $Root

function Show-Ok([string]$Text) { Write-Host "  [OK] $Text" -ForegroundColor Green }
function Show-Warn([string]$Text) { Write-Host "  [!] $Text" -ForegroundColor Yellow }

function Stop-Launcher([string]$Message, [int]$Code) {
    Write-Host ""
    Write-Host "[失败] $Message" -ForegroundColor Red
    if (-not $Check) {
        Write-Host ""
        Read-Host "按回车键退出" | Out-Null
    }
    exit $Code
}

# 一次性验证"版本够新 + 六个依赖都能导入"，成功时返回一行版本信息
# 注意：Python 代码里只用单引号，PowerShell 5.1 传参时会吞掉双引号
$ProbeCode = @'
import sys
assert sys.version_info >= (3, 10), '需要 Python 3.10 或更高版本'
import pandas, numpy, scipy, matplotlib, sklearn, PySide6
print('{} | pandas {} | PySide6 {}'.format(sys.version.split()[0], pandas.__version__, PySide6.__version__))
'@

$BasicProbe = 'import sys; print(''{} | {}''.format(sys.version.split()[0], sys.executable))'

function Resolve-Exe([string]$Exe) {
    if (-not $Exe) { return $null }
    if ($Exe -match '^[A-Za-z]:\\') {
        if (Test-Path -LiteralPath $Exe) { return (Resolve-Path -LiteralPath $Exe).Path }
        return $null
    }
    $cmd = Get-Command $Exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    return $null
}

function Test-PythonFull([string]$Exe) {
    $path = Resolve-Exe $Exe
    if (-not $path) { return $null }
    try {
        $out = & $path -c $ProbeCode 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) {
            return (($out | Select-Object -Last 1).Trim())
        }
    } catch { }
    return $null
}

function Test-PythonBasic([string]$Exe) {
    $path = Resolve-Exe $Exe
    if (-not $path) { return $null }
    try {
        $out = & $path -c $BasicProbe 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) {
            return (($out | Select-Object -Last 1).Trim())
        }
    } catch { }
    return $null
}

function Get-PythonCandidates {
    $list = @()
    if ($env:DATALENS_PYTHON) { $list += $env:DATALENS_PYTHON }

    # py 启动器登记的版本（-0p 每行末尾是解释器路径）
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $pyList = & py -0p 2>$null
        foreach ($line in ($pyList -split "`r?`n")) {
            if ($line -match '([A-Za-z]:\\\S.*?python\.exe)') { $list += $Matches[1].Trim() }
        }
    }

    # 常见安装位置（Anaconda / Miniconda / 官方安装包）
    $list += 'D:\anaconda3\python.exe'
    $list += (Join-Path $env:USERPROFILE 'anaconda3\python.exe')
    $list += (Join-Path $env:ProgramData 'anaconda3\python.exe')
    $list += (Join-Path $env:USERPROFILE 'miniconda3\python.exe')
    $list += (Join-Path $env:LOCALAPPDATA 'miniconda3\python.exe')

    foreach ($pattern in @(
            (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*\python.exe'),
            'C:\Python*\python.exe',
            'D:\Python*\python.exe',
            'C:\Program Files\Python*\python.exe'
        )) {
        foreach ($f in (Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue)) { $list += $f.FullName }
    }

    # PATH 上的 python / python3（跳过会打开应用商店的 WindowsApps 占位符）
    foreach ($name in @('python', 'python3')) {
        foreach ($cmd in (Get-Command $name -All -ErrorAction SilentlyContinue)) {
            if ($cmd.Source -and $cmd.Source -notmatch 'WindowsApps') { $list += $cmd.Source }
        }
    }

    return ($list | Where-Object { $_ } | Select-Object -Unique)
}

# ---------- 开始 ----------
Write-Host ""
Write-Host "  DataLens 一键启动" -ForegroundColor Cyan
Write-Host "  ----------------------------------------" -ForegroundColor DarkGray

if (-not (Test-Path -LiteralPath (Join-Path $Root 'run_data_lens.py'))) {
    Stop-Launcher "找不到 run_data_lens.py。请把本脚本放在项目根目录（与 run_data_lens.py 同级）。" 4
}

$candidates = Get-PythonCandidates
$python = $null
$version = $null
foreach ($exe in $candidates) {
    $ver = Test-PythonFull $exe
    if ($ver) { $python = (Resolve-Exe $exe); $version = $ver; break }
}

if (-not $python) {
    $fallback = $null
    $fallbackVersion = $null
    foreach ($exe in $candidates) {
        $ver = Test-PythonBasic $exe
        if ($ver) { $fallback = (Resolve-Exe $exe); $fallbackVersion = $ver; break }
    }

    if (-not $fallback) {
        Stop-Launcher ("没有找到可用的 Python 3.10+。`r`n" +
            "  请先安装 Python 3.11（安装时勾选 Add python.exe to PATH），`r`n" +
            "  或安装 Anaconda，然后重新双击本脚本。`r`n" +
            "  下载地址：https://www.python.org/downloads/") 2
    }

    Show-Warn "找到 Python：$fallbackVersion"
    Show-Warn "但缺少运行依赖：pandas / scipy / matplotlib / scikit-learn / PySide6"

    if ($Check) {
        Stop-Launcher "依赖不完整。请先执行：`"$fallback`" -m pip install -r requirements.txt" 3
    }

    $answer = Read-Host "  是否立即安装 requirements.txt？（需要联网，约 3-5 分钟）[Y/N]"
    if ($answer -notmatch '^[Yy]') {
        Stop-Launcher "已取消。可手动执行：`"$fallback`" -m pip install -r requirements.txt" 3
    }

    & $fallback -m pip install -r (Join-Path $Root 'requirements.txt')
    if ($LASTEXITCODE -ne 0) {
        Stop-Launcher "依赖安装失败，请检查网络或代理后重试。" 3
    }

    $version = Test-PythonFull $fallback
    if (-not $version) {
        Stop-Launcher "依赖安装完成但仍无法导入，请查看上面的 pip 报错信息。" 3
    }
    $python = $fallback
}

Show-Ok "解释器：$python"
Show-Ok "环境：$version"

if ($Check) {
    & $python -c "import app.ui.shell; print('app import ok')" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Stop-Launcher "依赖齐全，但导入 app.ui.shell 失败，请检查项目文件是否完整。" 4
    }
    Show-Ok "项目导入检查通过（app.ui.shell）"
    Write-Host ""
    Write-Host "  检查完成：可以双击 启动DataLens.bat 了。" -ForegroundColor Green
    exit 0
}

# ---------- 解析要打开的数据 ----------
$target = $null
if ($TargetArgs -and $TargetArgs.Count -gt 0) {
    $maybe = $TargetArgs[0]
    if (Test-Path -LiteralPath $maybe) {
        $target = (Resolve-Path -LiteralPath $maybe).Path
        Show-Ok "启动数据：$target"
    } else {
        Show-Warn "传入的路径不存在，将直接打开空界面：$maybe"
    }
}

$mainScript = Join-Path $Root 'run_data_lens.py'

# ---------- 后台静默启动 ----------
if ($Quiet) {
    $pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
    if (-not (Test-Path -LiteralPath $pythonw)) { $pythonw = $python }
    $argText = '"{0}"' -f $mainScript
    if ($target) { $argText = $argText + ' "' + $target + '"' }
    Start-Process -FilePath $pythonw -ArgumentList $argText -WorkingDirectory $Root | Out-Null
    Write-Host ""
    Write-Host "  已在后台启动 DataLens（无控制台窗口）。" -ForegroundColor Green
    exit 0
}

# ---------- 正常启动（保留控制台，出错看得见） ----------
$env:QT_API = 'PySide6'
$env:PYTHONIOENCODING = 'utf-8'
Write-Host ""
Write-Host "  正在启动 DataLens……" -ForegroundColor Green
if ($target) {
    & $python $mainScript $target
} else {
    & $python $mainScript
}
$code = $LASTEXITCODE
if ($code -ne 0) {
    Stop-Launcher "DataLens 异常退出（代码 $code）。如果窗口一闪而过，请把上面的报错发给我。" $code
}
Write-Host "  DataLens 已退出。" -ForegroundColor DarkGray
Start-Sleep -Seconds 2
exit 0


