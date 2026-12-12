param(
    [Parameter(Mandatory)] [string] $Baseline,
    [Parameter(Mandatory)] [string] $Candidate
)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Run this rehearsal on a disposable GitHub-hosted Windows runner.'
}

$Baseline = (Resolve-Path $Baseline).Path
$Candidate = (Resolve-Path $Candidate).Path
$installDir = Join-Path $env:LOCALAPPDATA 'Programs\dotrix'
$exe = Join-Path $installDir 'dotrix.exe'
$uninstaller = Join-Path $installDir 'Uninstall dotrix.exe'
$archive = Join-Path $installDir 'resources\app.asar'
$backup = Join-Path $env:RUNNER_TEMP 'dotrix-rehearsal-profile'
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$markerContents = [guid]::NewGuid().ToString()
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$shortcut = Join-Path $desktop 'dotrix.lnk'

function Invoke-Installer([string] $Path) {
    $process = Start-Process -FilePath $Path -ArgumentList '/S', '/currentuser' -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "Installer exited with code $($process.ExitCode): $Path" }
}

function Get-Registration {
    if (!(Test-Path $uninstallKey)) { return }
    Get-ChildItem $uninstallKey | Get-ItemProperty | Where-Object { $_.DisplayName -cmatch '^dotrix(?: \d|$)' }
}

function Assert-Installed {
    $registrations = @(Get-Registration)
    if ($registrations.Count -ne 1) { throw "Expected one per-user uninstall registration, found $($registrations.Count)." }
    Write-Output "Installed registration: $($registrations[0].DisplayName)"
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if (!(Test-Path $exe) -or !(Test-Path $shortcut) -or $link.TargetPath -ne $exe) {
        throw 'Installed executable or desktop shortcut is missing or has moved.'
    }
}

function Start-InstalledApp {
    $observedProfile = $null
    $process = Start-Process -FilePath $exe -PassThru
    try {
        $deadline = (Get-Date).AddSeconds(45)
        do {
            Start-Sleep -Milliseconds 500
            $process.Refresh()
            if ($process.HasExited) { throw "The desktop app exited with code $($process.ExitCode)." }
            if ($process.MainWindowHandle -eq [IntPtr]::Zero) { continue }
            $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $($process.Id) AND Name = 'dotrix.exe'"
            foreach ($child in $children) {
                if ($child.CommandLine -match '(?:"--user-data-dir=([^"]+)"|--user-data-dir="([^"]+)"|--user-data-dir=([^\s"]+))') {
                    $reportedPath = $Matches[1] ?? $Matches[2] ?? $Matches[3]
                    $observedProfile = [IO.Path]::GetFullPath($reportedPath)
                    break
                }
            }
        } until ($observedProfile -or (Get-Date) -gt $deadline)
        if (!$observedProfile) { throw 'The installed app did not open a window and report its Electron profile.' }
        $appDataRoot = [IO.Path]::GetFullPath($env:APPDATA).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
        if (!$observedProfile.StartsWith($appDataRoot, [StringComparison]::OrdinalIgnoreCase) -or
            !(Test-Path -LiteralPath $observedProfile -PathType Container)) {
            throw 'Electron reported a missing profile or one outside the disposable roaming profile.'
        }
        return $observedProfile
    } finally {
        if (!$process.HasExited) {
            [void] $process.CloseMainWindow()
            if (!$process.WaitForExit(15000)) { Stop-Process -Id $process.Id -Force }
        }
    }
}

function Assert-Profile([string] $Observed) {
    if ($Observed -ne $profileDir) { throw "Electron opened a different profile: $Observed" }
    if (!(Test-Path $marker) -or (Get-Content $marker -Raw).Trim() -cne $markerContents) {
        throw 'The disposable desktop profile did not survive.'
    }
}

if ((Test-Path $installDir) -or (Test-Path $shortcut) -or @(Get-Registration).Count -ne 0) {
    throw 'The disposable Windows account already has a desktop installation or profile.'
}

$os = Get-CimInstance Win32_OperatingSystem
Write-Output "Windows $($os.Version) build $($os.BuildNumber)"
foreach ($asset in @($Baseline, $Candidate)) {
    $checksum = (Get-FileHash $asset -Algorithm SHA256).Hash
    $signature = (Get-AuthenticodeSignature $asset).Status
    Write-Output "$(Split-Path $asset -Leaf) SHA256=$checksum signature=$signature"
}

Invoke-Installer $Baseline
Assert-Installed
$profileDir = Start-InstalledApp
$marker = Join-Path $profileDir 'installer-rehearsal.txt'
Write-Output "Released Electron profile: $profileDir"
$baselineAppHash = (Get-FileHash $archive).Hash
Set-Content -Path $marker -Value $markerContents
Copy-Item $profileDir $backup -Recurse
Write-Output 'Released installer registered one app, created a shortcut, and opened the profile.'

Invoke-Installer $Candidate
Assert-Installed
Assert-Profile (Start-InstalledApp)
if ((Get-FileHash $archive).Hash -eq $baselineAppHash) { throw 'The candidate did not replace the released app payload.' }
& (Join-Path $installDir 'resources\dotrix\kunl.exe') --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'The installed candidate CLI did not start.' }
Write-Output 'Candidate replaced the app in place, preserved the profile, and started the bundled CLI.'

Invoke-Installer $uninstaller
if ((Test-Path $exe) -or (Test-Path $shortcut) -or @(Get-Registration).Count -ne 0) {
    throw 'Uninstall did not remove the app, shortcut, and uninstall registration.'
}
Invoke-Installer $Baseline
Assert-Installed
if (Test-Path -LiteralPath $profileDir) {
    Move-Item -LiteralPath $profileDir -Destination (Join-Path $env:RUNNER_TEMP 'dotrix-rehearsal-candidate-profile')
}
New-Item -ItemType Directory -Path (Split-Path $profileDir -Parent) -Force | Out-Null
Copy-Item -LiteralPath $backup -Destination $profileDir -Recurse
Assert-Profile (Start-InstalledApp)
if ((Get-FileHash $archive).Hash -ne $baselineAppHash) { throw 'Rollback did not reinstall the released payload.' }
Write-Output 'Rollback reinstalled the released app and reopened its restored profile.'
