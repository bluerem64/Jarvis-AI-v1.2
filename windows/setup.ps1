# Gets everything Jarvis needs on Windows into this folder, makes the shortcut "Jarvis", and starts him. Safe to run again: it only
# does what is missing. Start it with "Set up on Windows.bat".
#
# Made for the PowerShell 5.1 that every Windows has. That one takes a file like this for the PC's old character set, so only plain
# letters may stand in here. Paths are given with -LiteralPath, because a folder may be called "Jarvis [1]".

param([switch]$Unattended)  # for automatic tests: asks nothing, and doesn't start him

$PYTHON = 'cpython-3.13.18+20261215-x86_64-pc-windows-msvc-install_only.tar.gz'
$PYTHON_FROM = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/' + $PYTHON.Replace('+', '%2B')
$PYTHON_SHA = '92289fa6f7d1a60d0f2d16518af4e18061a6a2f9408876ff8b74a7c7e87c212b'
$LONGEST_FOLDER = 90  # letters. The longest path in the packages has 156 more, and many programs stop at 260

$ErrorActionPreference = 'Stop'

function Stop-Here([string]$Text) {
    Write-Host ''
    Write-Host $Text
    exit 1
}

if ($ExecutionContext.SessionState.LanguageMode -ne 'FullLanguage') {
    Stop-Here ("Windows doesn't let me set up Jarvis: Smart App Control, or a rule of your company or school, blocks it.`n" +
               '"Start here.txt" says what you can do.')
}
trap {
    Stop-Here "That didn't work: $($_.Exception.Message)`nTry it again. What has already been done is kept."
}
if (-not [Environment]::Is64BitOperatingSystem -or [Environment]::OSVersion.Version.Build -lt 17763) {
    Stop-Here 'Jarvis needs Windows 11, or a 64-bit Windows 10 with its updates.'
}

$root = Split-Path -Parent $PSScriptRoot
if ($root.Length -gt $LONGEST_FOLDER) {
    Stop-Here "This folder is too deep inside other folders for Windows:`n  $root`nMove it to a shorter place, such as C:\Jarvis, and try again."
}
Set-Location -LiteralPath $root
$python = "$root\.python\python.exe"
$own = "$root\.venv\Scripts\python.exe"  # the same Python, with Jarvis's packages

function Read-Text([string]$File) {
    if (Test-Path -LiteralPath $File) { [IO.File]::ReadAllText($File) } else { '' }
}

# What is missing. Each of these notes is only written when its part is complete.
$needsPython = (Read-Text "$root\.python\complete") -ne $PYTHON_SHA -or -not (Test-Path -LiteralPath $python)
$needsPackages = (Read-Text "$root\.venv\installed") -cne (Read-Text "$root\requirements.txt")
# The packages remember where Python stands, so that is written anew when this folder has moved. It takes no download.
$about = Read-Text "$root\.venv\pyvenv.cfg"
$needsPlace = $needsPython -or $needsPackages -or -not (Test-Path -LiteralPath $own) -or
    -not ($about -split '\r?\n' -contains "home = $root\.python")

if ($needsPython -or $needsPackages) {
    $what, $size = if ($needsPython) { "Python 3.13 and the packages he uses", 260 } else { "the packages he uses", 210 }
    Write-Host 'Jarvis needs a few things that are not in this folder yet.'
    Write-Host ''
    Write-Host "  Now:                 $what, about $size MB, from github.com and pypi.org"
    Write-Host '  When he first runs:  what he needs to understand speech, about 480 MB, from huggingface.co'
    Write-Host ''
    Write-Host 'He needs about 1.5 GB of space for it.'
    if (-not $Unattended -and (Read-Host 'Download them? Type y for yes, and press Enter') -notmatch '^\s*y') {
        Stop-Here 'Nothing was changed.'
    }
}

if ($needsPython -or $needsPlace) {
    $running = Get-Process -Name python, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith("$root\.", [StringComparison]::OrdinalIgnoreCase) }
    if ($running) {
        Stop-Here 'Jarvis is open. Quit him first (right-click his icon near the clock, then Quit Jarvis), and try again.'
    }
}

if ($needsPython) {
    Write-Host 'Getting Python...'
    $tar = "$env:SystemRoot\System32\tar.exe"
    if (-not (Test-Path -LiteralPath $tar)) { Stop-Here 'This Windows is too old to unpack Python. Install its updates, and try again.' }
    $file = "$root\.python.tar.gz"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try {
        (New-Object Net.WebClient).DownloadFile($PYTHON_FROM, $file)
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $PYTHON_SHA) {
            Stop-Here 'Python did not arrive intact. Try again.'
        }
        if (Test-Path -LiteralPath "$root\.python") { Remove-Item -LiteralPath "$root\.python" -Recurse -Force }
        [void][IO.Directory]::CreateDirectory("$root\.python")
        & $tar -xzf .python.tar.gz -C .python --strip-components 1  # names without the folder's own, which may have letters tar can't read
        if ($LASTEXITCODE) { Stop-Here "Python couldn't be unpacked. Is there enough space on the disk?" }
        [IO.File]::WriteAllText("$root\.python\complete", $PYTHON_SHA)
    } finally {
        Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue
    }
}
if ($needsPlace) {
    $how = @('-m', 'venv')
    if ($about -and $about -notmatch '(?m)^version = 3\.13\.') { $how += '--clear' }  # packages for another Python would not run
    & $python @how .venv
    if ($LASTEXITCODE) { Stop-Here "The folder for the packages couldn't be made." }
}
if ($needsPackages) {
    Write-Host 'Getting the packages. This can take some minutes...'
    & $own -m pip install --quiet --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE) { Stop-Here 'The packages did not arrive. Is this PC online? Try again: what has arrived is kept.' }
    Copy-Item -LiteralPath "$root\requirements.txt" -Destination "$root\.venv\installed" -Force
}

& $own windows\shortcut.py
if ($LASTEXITCODE) { Stop-Here "The shortcut couldn't be made." }
# "Start with Windows" in his Settings has a shortcut of its own. When this folder has moved, that one leads nowhere.
$login = Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk'
if (Test-Path -LiteralPath $login) {
    $leadsTo = (New-Object -ComObject WScript.Shell).CreateShortcut($login).TargetPath
    if (-not $leadsTo -or -not (Test-Path -LiteralPath $leadsTo)) { & $own -c 'from jarvis import startup; startup.set_on(True)' }
}
# This file was allowed to run, so its neighbor from the same download needn't be asked about again.
Unblock-File -LiteralPath "$root\Check Jarvis.bat", "$root\Set up on Windows.bat" -ErrorAction SilentlyContinue

Write-Host ''
Write-Host 'Done. From now on, double-click the shortcut "Jarvis" in this folder.'
if (-not (Test-Path -LiteralPath "$HOME\.local\bin\claude.exe") -and -not (Get-Command claude.exe -ErrorAction SilentlyContinue)) {
    Write-Host 'To use your Claude plan, also install Claude Code: https://claude.com/code'
}
if (-not $Unattended) {
    Write-Host 'Starting him now...'
    Start-Process -FilePath "$root\Jarvis.lnk"
}
exit 0
