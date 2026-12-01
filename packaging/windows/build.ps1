<#
  build.ps1 – בניית "ספריה ביתית" ל-Windows: בדיקות, PyInstaller, ומתקין (Inno Setup).

  הרצה (ב-PowerShell, מתיקיית הפרויקט או מכל מקום):
      powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
  או לחיצה כפולה על build.bat שליד הקובץ.

  דרישות במחשב הבנייה (Windows 10/11 x64):
    - Python 3.12 או 3.13 מ-python.org (או: winget install Python.Python.3.12)
    - Inno Setup 6 (winget install JRSoftware.InnoSetup) – בשביל קובץ ההתקנה.
      בלעדיו נבנית רק גרסה ניידת (zip).
    - אינטרנט – להתקנת החבילות ולהורדת מתקין WebView2 (פעם אחת).

  מה נוצר:
    dist\HomeLibrary-Setup-<גרסה>.exe     קובץ ההתקנה (זה מה שמריצים במחשב היעד)
    dist\HomeLibrary-portable-<גרסה>.zip  גרסה ניידת (חילוץ והפעלה של HomeLibrary.exe)

  קבצי העבודה (סביבת Python, PyInstaller) נשמרים מחוץ לתיקיית הפרויקט, ב-
  %LOCALAPPDATA%\HomeLibraryBuild – כדי לא להעמיס על Dropbox / OneDrive.

  פרמטרים:
    -SkipTests      בלי הרצת pytest
    -SkipInstaller  בלי Inno Setup (רק התיקייה וה-zip)
    -BuildUi        בנייה מחדש של הממשק (דורש Node.js); בדרך כלל לא צריך – ui_dist כבר בנוי
    -Clean          מחיקת סביבת הבנייה והתחלה מחדש
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [switch]$BuildUi,
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest מהיר יותר בלי פס התקדמות

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $Here '..\..')).Path
$Work = Join-Path $env:LOCALAPPDATA 'HomeLibraryBuild'
$Venv = Join-Path $Work 'venv'
$Dist = Join-Path $Root 'dist'

function Step($text) { Write-Host ''; Write-Host "==> $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host ''; Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- Python
function Find-Python {
    # מעדיפים את ה-launcher (py) עם 3.13 / 3.12; אחרת python מה-PATH
    foreach ($v in @('3.13', '3.12')) {
        try {
            $exe = & py "-$v" -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        } catch { }
    }
    try {
        $exe = & python -c 'import sys; print(sys.executable if sys.version_info >= (3, 12) else str())' 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe -and $exe.Trim()) { return $exe.Trim() }
    } catch { }
    return $null
}

Step "Project: $Root"
if ($Clean -and (Test-Path $Work)) { Step 'Removing old build environment'; Remove-Item -Recurse -Force $Work }
New-Item -ItemType Directory -Force -Path $Work, $Dist | Out-Null

$Python = Find-Python
if (-not $Python) { Fail 'Python 3.12+ not found. Install it from python.org (or: winget install Python.Python.3.12) and run again.' }
Step "Python: $Python"

if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
    Step "Creating build environment in $Venv"
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Fail 'venv creation failed' }
}
$Py = Join-Path $Venv 'Scripts\python.exe'

Step 'Installing packages (homelib + pywebview + PyInstaller)'
& $Py -m pip install --upgrade pip --quiet
& $Py -m pip install --quiet -e "$Root[dev,app,build]"
if ($LASTEXITCODE -ne 0) { Fail 'pip install failed' }

# ---------------------------------------------------------------- בדיקות סביבה
Step 'Checking SQLite FTS5 and Windows credential store'
& $Py -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('create virtual table t using fts5(x)'); print('  sqlite', sqlite3.sqlite_version, 'FTS5 ok')"
if ($LASTEXITCODE -ne 0) { Fail 'This Python build has no SQLite FTS5 (needed for search). Use Python from python.org.' }
& $Py -c "import keyring; b=keyring.get_keyring(); print('  keyring backend:', type(b).__module__ + '.' + type(b).__name__)"

$Version = (& $Py -c 'import homelib; print(homelib.__version__)').Trim()
Step "Version: $Version"

# ---------------------------------------------------------------- ממשק (אופציונלי)
if ($BuildUi) {
    Step 'Building UI (npm)'
    Push-Location (Join-Path $Root 'ui')
    try {
        & npm ci; if ($LASTEXITCODE -ne 0) { Fail 'npm ci failed' }
        & npm run build; if ($LASTEXITCODE -ne 0) { Fail 'npm run build failed' }
    } finally { Pop-Location }
}
if (-not (Test-Path (Join-Path $Root 'src\homelib\ui_dist\index.html'))) { Fail 'UI is not built (src\homelib\ui_dist). Run again with -BuildUi.' }

# ---------------------------------------------------------------- בדיקות
if (-not $SkipTests) {
    Step 'Running tests (pytest)'
    Push-Location $Root
    try {
        $env:HOMELIB_DATA_DIR = ''
        & $Py -m pytest -q -p no:cacheprovider
        if ($LASTEXITCODE -ne 0) { Fail 'Tests failed (run with -SkipTests to build anyway)' }
    } finally { Pop-Location }
}

# ---------------------------------------------------------------- version_info.txt (פרטי הקובץ ב-Windows)
$parts = @($Version -split '[^0-9]+' | Where-Object { $_ -ne '' } | Select-Object -First 4)
while ($parts.Count -lt 4) { $parts += '0' }
$tuple = ($parts -join ', ')
$versionInfo = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($tuple), prodvers=($tuple), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040D04B0', [
      StringStruct('CompanyName', 'HomeLibrary'),
      StringStruct('FileDescription', 'HomeLibrary - home book catalog'),
      StringStruct('FileVersion', '$Version'),
      StringStruct('InternalName', 'HomeLibrary'),
      StringStruct('OriginalFilename', 'HomeLibrary.exe'),
      StringStruct('ProductName', 'HomeLibrary'),
      StringStruct('ProductVersion', '$Version')])]),
    VarFileInfo([VarStruct('Translation', [1037, 1200])])
  ]
)
"@
[System.IO.File]::WriteAllText((Join-Path $Here 'version_info.txt'), $versionInfo, [System.Text.Encoding]::ASCII)

# ---------------------------------------------------------------- PyInstaller
Step 'Packaging with PyInstaller'
$PyiDist = Join-Path $Work 'dist'
$PyiWork = Join-Path $Work 'pyinstaller'
& $Py -m PyInstaller (Join-Path $Here 'HomeLibrary.spec') --noconfirm --clean --distpath $PyiDist --workpath $PyiWork
if ($LASTEXITCODE -ne 0) { Fail 'PyInstaller failed' }
$AppDir = Join-Path $PyiDist 'HomeLibrary'

Step 'Smoke test of the packaged command line (homelib.exe)'
$smoke = Join-Path $Work 'smoke-data'
if (Test-Path $smoke) { Remove-Item -Recurse -Force $smoke }
& (Join-Path $AppDir 'homelib.exe') --data-dir $smoke init
if ($LASTEXITCODE -ne 0) { Fail 'Packaged homelib.exe failed (see output above)' }
& (Join-Path $AppDir 'homelib.exe') --data-dir $smoke stats | Out-Null
Remove-Item -Recurse -Force $smoke

# ---------------------------------------------------------------- גרסה ניידת (zip)
Step 'Creating portable zip'
$zip = Join-Path $Dist "HomeLibrary-portable-$Version.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path $AppDir -DestinationPath $zip
Write-Host "  $zip"

# ---------------------------------------------------------------- מתקין
if ($SkipInstaller) { Step 'Done (installer skipped).'; exit 0 }

$Iscc = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $Iscc) {
    Write-Host ''
    Write-Host 'Inno Setup 6 was not found, so only the portable zip was created.' -ForegroundColor Yellow
    Write-Host 'Install it (winget install JRSoftware.InnoSetup) and run this script again to get HomeLibrary-Setup.exe.' -ForegroundColor Yellow
    exit 0
}

Step 'Downloading the Microsoft Edge WebView2 bootstrapper (for PCs that do not have it yet)'
$wv2 = Join-Path $Work 'MicrosoftEdgeWebview2Setup.exe'
$wv2Arg = @()
try {
    if (-not (Test-Path $wv2)) { Invoke-WebRequest -Uri 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $wv2 -UseBasicParsing }
    $wv2Arg = @("/DWebView2Setup=$wv2")
} catch {
    Write-Host '  Could not download it; the installer will be built without it (Windows 11 / updated Windows 10 already have WebView2).' -ForegroundColor Yellow
}

Step "Building installer with $Iscc"
& $Iscc "/DAppVersion=$Version" "/DSourceDir=$AppDir" "/DOutputDir=$Dist" @wv2Arg (Join-Path $Here 'installer.iss')
if ($LASTEXITCODE -ne 0) { Fail 'Inno Setup failed' }

Step 'Done.'
Write-Host "  Installer: $(Join-Path $Dist "HomeLibrary-Setup-$Version.exe")" -ForegroundColor Green
Write-Host "  Portable : $zip" -ForegroundColor Green
