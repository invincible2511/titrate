# Install Titrate on Windows, then start the guided setup.
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
# Uses uv (https://docs.astral.sh/uv/), installing it first with Astral's official installer if it is missing.
$ErrorActionPreference = "Stop"

function Refresh-Path {
    # Read PATH the way a new terminal would, so tools installed just now are found.
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}

$originalPath = $env:Path
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv, the Python tool manager Titrate uses..."
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    if ($LASTEXITCODE -ne 0) { throw "The uv installer failed" }
    Refresh-Path
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv was installed but cannot be found; open a new terminal and run this again" }
}

Write-Host "Installing Titrate..."
uv tool install --upgrade "titrate-ai[mcp]"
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
    Write-Host "Tip: run 'uv tool update-shell' and open a new terminal so the titrate command is found."
}
# Ask questions only when someone can answer them (not in CI or another script).
if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
    Write-Host "Done. Run 'titrate setup' to choose your skills and connect your AI tools."
} else {
    & (Join-Path $bin "titrate.exe") setup
}
