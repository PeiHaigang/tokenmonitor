# scripts/release.ps1
# Build AiTokenMonitor and publish a GitHub Release.
#
# Two publishing backends are supported (auto-selected):
#   1. GitHub CLI (gh)  -> used when `gh` is installed and authenticated.
#   2. GitHub REST API  -> used as a fallback when `gh` is NOT installed.
#                          Requires the env var GITHUB_TOKEN (a Personal Access
#                          Token with `repo` scope). The token is read from the
#                          environment only and is never written to disk.
#
# Prerequisites:
#   - A clean working tree on the commit you want to release.
#   - EITHER `gh auth login`  OR  `$env:GITHUB_TOKEN = "<pat>"`.
#
# Usage:
#   .\scripts\release.ps1 -Version 0.2.0             # build + publish release
#   .\scripts\release.ps1 -Version 0.2.0 -NoBuild    # skip PyInstaller, just package & publish
#   .\scripts\release.ps1 -Version 0.2.0 -TagAndPush # ALSO create+push a local git tag
#                                                    # (this triggers the tag-based GitHub Actions
#                                                    #  release workflow if one is configured)
#
# Note: by default this script does NOT push a git tag, so it will not trigger the
# tag-based GitHub Actions release workflow (.github/workflows/release.yml). Pass
# -TagAndPush only if you intentionally want both this script AND Actions to run.

param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^\d+\.\d+\.\d+(-.+)?$')]
    [string]$Version,

    [switch]$NoBuild,
    [switch]$TagAndPush
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$tag = "v$Version"

# ---------------------------------------------------------------------------
# 1. Build (optional)
# ---------------------------------------------------------------------------
if (-not $NoBuild) {
    Write-Host "==> Setting up venv and installing dependencies"
    if (-not (Test-Path ".venv")) { python -m venv .venv }
    .\.venv\Scripts\python.exe -m pip install -q --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -q -e ".[dev]"

    Write-Host "==> PyInstaller build"
    $env:PYTHONPATH = "src"
    .\.venv\Scripts\python.exe -m PyInstaller packaging/ai_token_monitor.spec --noconfirm
}

# ---------------------------------------------------------------------------
# 2. Verify single-file build output (spec produces dist\AiTokenMonitor.exe)
# ---------------------------------------------------------------------------
$exe = Join-Path "dist" "AiTokenMonitor.exe"
if (-not (Test-Path $exe)) {
    Write-Error "PyInstaller did not produce $exe. Aborting release."
    exit 1
}

# ---------------------------------------------------------------------------
# 3. Package zip + checksum
# ---------------------------------------------------------------------------
$zip = Join-Path "dist" "AiTokenMonitor-v$Version.zip"
Compress-Archive -Path $exe -DestinationPath $zip -Force
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
$checksum = Join-Path "dist" "checksum-v$Version.sha256"
"$hash  AiTokenMonitor-v$Version.zip" | Out-File -Encoding utf8 $checksum
Write-Host "==> Packed $zip ($([math]::Round((Get-Item $zip).Length / 1MB, 2)) MB)"

# ---------------------------------------------------------------------------
# 4. Optional git tag + push (default OFF so it won't trigger tag-based Actions)
# ---------------------------------------------------------------------------
if ($TagAndPush) {
    Write-Host "==> Creating and pushing git tag $tag"
    git tag $tag
    git push origin $tag
}

# ---------------------------------------------------------------------------
# 5. Publish release
# ---------------------------------------------------------------------------
$hasGh = [bool](Get-Command gh -ErrorAction SilentlyContinue)

if ($hasGh) {
    # ---- Backend 1: GitHub CLI ----
    Write-Host "==> Creating GitHub release $tag (via gh)"
    gh release create $tag `
        --title $tag `
        --generate-notes `
        $zip $checksum
    Write-Host "==> Release $tag published successfully (gh)."
} else {
    # ---- Backend 2: GitHub REST API ----
    Write-Host "==> gh not found, falling back to GitHub REST API"

    $token = $env:GITHUB_TOKEN
    if (-not $token) {
        Write-Error ("GITHUB_TOKEN environment variable is not set. Set it to a Personal Access Token " +
                     "with 'repo' scope, e.g.  $env:GITHUB_TOKEN = 'ghp_xxx'  ; or install gh and run 'gh auth login'.")
        exit 1
    }

    # Resolve owner/repo from the 'origin' remote URL.
    $remote = git remote get-url origin
    if ($remote -notmatch 'github\.com[:/]([^/]+)/(.+?)(?:\.git)?$') {
        Write-Error "Could not parse owner/repo from git remote '$remote'. Use an HTTPS or SSH github.com remote."
        exit 1
    }
    $owner = $Matches[1]
    $repo = $Matches[2]
    $apiBase = "https://api.github.com/repos/$owner/$repo"

    $headers = @{
        Authorization = "Bearer $token"
        Accept        = "application/vnd.github+json"
    }

    Write-Host "==> Creating release for $owner/$repo @ $tag"
    $body = @{
        tag_name               = $tag
        name                   = $tag
        generate_release_notes = $true
    } | ConvertTo-Json -Compress

    try {
        $release = Invoke-RestMethod -Uri "$apiBase/releases" -Method Post `
            -Headers $headers -Body $body -ContentType "application/json"
    } catch {
        Write-Error "Failed to create release via GitHub API: $_"
        exit 1
    }

    $uploadUrl = $release.upload_url -replace '\{\?name,label\}$', ''

    foreach ($file in @($zip, $checksum)) {
        $name = Split-Path $file -Leaf
        $contentType = if ($name.EndsWith('.zip')) { 'application/zip' } else { 'text/plain' }
        Write-Host "==> Uploading asset $name"
        try {
            Invoke-RestMethod -Uri "${uploadUrl}?name=$name" -Method Post `
                -Headers $headers -InFile $file -ContentType $contentType
        } catch {
            Write-Error "Failed to upload asset $name : $_"
            exit 1
        }
    }

    Write-Host "==> Release $tag published successfully (API)."
}
