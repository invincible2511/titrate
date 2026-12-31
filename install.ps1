# Install Titrate on Windows, then start the guided setup.
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
# Uses uv (https://docs.astral.sh/uv/), installing it first with Astral's official installer if it is missing.
$ErrorActionPreference = "Stop"

function Refresh-Path {
    # Read PATH the way a new terminal would, so tools installed just now are found.
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}

$originalPath = $env:Path
$newUv = ""
$newTerminal = $false
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv, the Python tool manager Titrate uses..."
    # A terminal opened by a program that PowerShell 7 started inherits its modules, which Windows PowerShell cannot load.
    $modules = $env:PSModulePath
    $env:PSModulePath = [Environment]::GetEnvironmentVariable("PSModulePath", "Machine")
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex" | Out-Null
    $env:PSModulePath = $modules
    if ($LASTEXITCODE -ne 0) { throw "The uv installer failed" }
    Refresh-Path
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv was installed but cannot be found; open a new terminal and run this again" }
    $newUv = Split-Path (Get-Command uv).Source
}

Write-Host "Installing Titrate. This can take a minute..."
# TITRATE_FROM names another package to install, such as a wheel; the tests of a clean computer use it.
$package = if ($env:TITRATE_FROM) { $env:TITRATE_FROM } else { "titrate-ai" }
uv tool install --quiet --upgrade $package
if ($LASTEXITCODE -ne 0) { throw "uv could not install titrate-ai" }

# uv writes UTF-8, and a user name may hold letters the console's own code page does not have.
$encoding = $null
try {
    $encoding = [Console]::OutputEncoding
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
} catch { }   # there is no console, as in a remote session
$bin = (uv tool dir --bin).Trim()
if ($encoding) { try { [Console]::OutputEncoding = $encoding } catch { } }
if (-not ($originalPath -split ";" | Where-Object { $_.TrimEnd("\") -eq $bin.TrimEnd("\") })) {
    # The installer of uv already added this folder, unless it put uv elsewhere. uv says "up-to-date" when an earlier
    # run added it and this is still the same terminal.
    if ($env:UV_NO_MODIFY_PATH -or $env:UV_UNMANAGED_INSTALL) {
        $newTerminal = $false
    } elseif ($newUv.TrimEnd("\") -eq $bin.TrimEnd("\")) {
        $newTerminal = $true
    } else {
        $uv, $extended = (Get-Command uv).Source, $env:Path
        $env:Path = $originalPath
        $ErrorActionPreference = "Continue"   # Windows PowerShell makes an error of its own of each line on stderr
        $said = & $uv tool update-shell 2>&1 | Out-String
        $newTerminal = $LASTEXITCODE -eq 0 -or $said -match "up-to-date"
        $ErrorActionPreference = "Stop"
        $env:Path = $extended
    }
    if (-not $newTerminal) { Write-Host "Add $bin to your PATH, so that the titrate command is found." }
}
# Ask questions only when someone can answer them (not in CI or another script).
if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
    Write-Host "Installed. Run 'titrate setup' to choose your skills and connect your AI tools."
} else {
    $env:Path = "$bin;$env:Path"
    & (Join-Path $bin "titrate.exe") setup
}
if ($newTerminal) { Write-Host "Open a new terminal first: this one does not know the titrate command yet." }
