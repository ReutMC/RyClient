[CmdletBinding()]
param(
    [string]$Repository = 'ReutMC/RyClient',
    [string]$SourcePath = ''
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$WorkflowFile = 'ryclient-windows-build.yml'
$GitHubApi = 'https://api.github.com'

function Write-Info([string]$Message) { Write-Host "[INFO] $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message) { Write-Host "[ OK ] $Message" -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host "[WARN] $Message" -ForegroundColor Yellow }
function Stop-WithMessage([string]$Message) {
    Write-Host "[ERROR] $Message" -ForegroundColor Red
    throw $Message
}

function Find-SourceRoot {
    if ($SourcePath -and (Test-Path -LiteralPath $SourcePath -PathType Container)) {
        return (Resolve-Path -LiteralPath $SourcePath).Path
    }

    $candidate = $PSScriptRoot
    for ($i = 0; $i -lt 4 -and $candidate; $i++) {
        if ((Test-Path (Join-Path $candidate 'Cargo.toml')) -and
            (Test-Path (Join-Path $candidate 'packages/oneclient_app/Cargo.toml'))) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
        $parent = Split-Path -Parent $candidate
        if (!$parent -or $parent -eq $candidate) { break }
        $candidate = $parent
    }

    Write-Host ''
    Write-Host 'مسیر پوشهٔ اصلی سورس RyClient را وارد کن؛ همان پوشه‌ای که Cargo.toml و پوشهٔ packages داخل آن است.' -ForegroundColor Yellow
    $entered = Read-Host 'Source folder path'
    if (!(Test-Path -LiteralPath $entered -PathType Container)) {
        Stop-WithMessage 'پوشهٔ واردشده پیدا نشد.'
    }
    return (Resolve-Path -LiteralPath $entered).Path
}

function Ensure-Git {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) { return $git.Source }

    Write-Warn 'Git نصب نیست؛ تلاش می‌کنم با winget آن را نصب کنم.'
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (!$winget) {
        Stop-WithMessage 'Git و winget پیدا نشدند. Git for Windows را نصب کن و دوباره همین فایل را اجرا کن: https://git-scm.com/download/win'
    }

    & $winget.Source install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        Stop-WithMessage 'نصب خودکار Git ناموفق بود. Git for Windows را نصب کن و دوباره اجرا کن.'
    }

    $possible = @(
        "$env:ProgramFiles\Git\cmd\git.exe",
        "$env:ProgramFiles\Git\bin\git.exe",
        "${env:ProgramFiles(x86)}\Git\cmd\git.exe",
        "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe"
    )
    foreach ($path in $possible) {
        if ($path -and (Test-Path -LiteralPath $path)) { return $path }
    }
    Stop-WithMessage 'Git نصب شد اما مسیر اجرایی آن پیدا نشد. پنجره را ببند و دوباره اجرا کن.'
}

function Invoke-Git([string]$GitExe, [string]$WorkingDirectory, [string[]]$GitArgs) {
    & $GitExe -C $WorkingDirectory @GitArgs
    if ($LASTEXITCODE -ne 0) {
        Stop-WithMessage "فرمان Git ناموفق بود: git $($GitArgs -join ' ')"
    }
}

function Get-GitHubToken {
    Write-Host ''
    Write-Host 'برای دسترسی به مخزن خصوصی/عمومی، یک GitHub Personal Access Token لازم است.' -ForegroundColor Yellow
    Write-Host 'توکن در فایل ذخیره نمی‌شود. آن را در چت یا برای هیچ‌کس ارسال نکن.' -ForegroundColor DarkGray
    $secure = Read-Host 'GitHub token' -AsSecureString
    if (!$secure -or $secure.Length -lt 10) { Stop-WithMessage 'توکن معتبر وارد نشد.' }
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

function Invoke-GitHubApi {
    param(
        [Parameter(Mandatory=$true)][string]$Method,
        [Parameter(Mandatory=$true)][string]$Uri,
        [Parameter(Mandatory=$true)][hashtable]$Headers,
        [string]$Body
    )
    try {
        if ($PSBoundParameters.ContainsKey('Body')) {
            return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $Headers -ContentType 'application/json' -Body $Body
        }
        return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $Headers
    }
    catch {
        $response = $_.Exception.Response
        $status = 'unknown'
        $responseBody = ''
        $requestId = ''
        if ($response) {
            try { $status = [string][int]$response.StatusCode } catch { }
            try { $requestId = [string]$response.Headers['X-GitHub-Request-Id'] } catch { }
            try {
                $stream = $response.GetResponseStream()
                if ($stream) {
                    $reader = New-Object System.IO.StreamReader($stream)
                    $responseBody = $reader.ReadToEnd()
                    $reader.Dispose()
                }
            } catch { }
        }
        if (!$responseBody) { $responseBody = $_.Exception.Message }
        throw "GitHub API error at $Method $Uri (HTTP $status). $responseBody Request-ID: $requestId"
    }
}

$workflow = @'
name: RyClient Windows Build

on:
  push:
    branches:
      - "ci/ryclient-build-*"
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ryclient-windows-${{ github.ref }}
  cancel-in-progress: true

jobs:
  build-windows:
    name: Build RyClient (Windows x64)
    runs-on: windows-latest
    timeout-minutes: 120
    steps:
      - name: Checkout source
        uses: actions/checkout@v4

      - name: Install stable Rust toolchain
        uses: dtolnay/rust-toolchain@stable

      - name: Cache Rust dependencies
        uses: Swatinem/rust-cache@v2

      - name: Verify OneClient workspace
        shell: pwsh
        run: |
          if (!(Test-Path "Cargo.toml")) { throw "Root Cargo.toml was not found." }
          if (!(Test-Path "packages/oneclient_app/Cargo.toml")) { throw "packages/oneclient_app/Cargo.toml was not found." }
          cargo --version
          rustc --version

      - name: Build RyClient
        shell: pwsh
        run: cargo build --release --locked -p oneclient_app

      - name: Create NSIS installer (optional)
        continue-on-error: true
        shell: pwsh
        run: |
          cargo install cargo-packager --locked
          if ($LASTEXITCODE -ne 0) { throw "cargo-packager installation failed" }
          cargo packager --release -p oneclient_app --formats nsis
          if ($LASTEXITCODE -ne 0) { throw "NSIS packaging failed" }

      - name: Upload Windows build artifacts
        uses: actions/upload-artifact@v4
        with:
          name: RyClient-Windows-x64-${{ github.sha }}
          path: |
            target/release/oneclient_app.exe
            target/release/bundle/nsis/*.exe
          if-no-files-found: error
          retention-days: 14
'@

$token = $null
$workDir = $null
$oldGitEnv = @{}
try {
    if ($Repository -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') {
        Stop-WithMessage 'نام مخزن باید به شکل Owner/Repository باشد.'
    }

    $source = Find-SourceRoot
    if (!(Test-Path (Join-Path $source 'Cargo.toml')) -or
        !(Test-Path (Join-Path $source 'packages/oneclient_app/Cargo.toml'))) {
        Stop-WithMessage 'این پوشه ریشهٔ درست OneClient/RyClient نیست؛ Cargo.toml و packages/oneclient_app/Cargo.toml باید وجود داشته باشند.'
    }

    $gitExe = Ensure-Git
    Write-Ok "Source: $source"
    Write-Info "Repository: $Repository"
    Write-Info 'در این کامپیوتر هیچ cargo build یا کامپایل اجرا نمی‌شود؛ فقط فایل‌ها با Git آپلود خواهند شد.'

    $token = (Get-GitHubToken).Trim()
    if ($token -match '\s') {
        Stop-WithMessage 'توکن شامل فاصله یا کاراکتر خط جدید است. دوباره آن را مستقیماً از GitHub کپی و وارد کن.'
    }
    if ($token -notmatch '^(github_pat_|ghp_|gho_|ghu_|ghs_|ghr_)') {
        Write-Warn 'پیشوند توکن با قالب‌های معمول GitHub مطابقت ندارد؛ ادامه می‌دهم اما نوع توکن را بررسی کن.'
    }

    # GitHub accepts both Bearer and token authorization schemes for PATs.
    $headers = @{
        Authorization = "Bearer $token"
        Accept = 'application/vnd.github+json'
        'X-GitHub-Api-Version' = '2022-11-28'
        'User-Agent' = 'RyClient-OneClick-Uploader'
    }

    Write-Info 'مرحله ۱/۲: اعتبارسنجی خود توکن از طریق GET /user...'
    try {
        $githubUser = Invoke-GitHubApi -Method Get -Uri "$GitHubApi/user" -Headers $headers
    }
    catch {
        if ($_.Exception.Message -match 'HTTP 401') {
            Write-Warn 'طرح Bearer با 401 رد شد؛ یک بار با طرح token امتحان می‌کنم.'
            $headers.Authorization = "token $token"
            $githubUser = Invoke-GitHubApi -Method Get -Uri "$GitHubApi/user" -Headers $headers
        }
        else { throw }
    }
    if (!$githubUser.login) { Stop-WithMessage 'GitHub پاسخ داد اما نام کاربری از توکن دریافت نشد.' }
    Write-Ok "Token authenticated as: $($githubUser.login)"

    Write-Info "مرحله ۲/۲: بررسی دسترسی به مخزن $Repository ..."
    $repoInfo = Invoke-GitHubApi -Method Get -Uri "$GitHubApi/repos/$Repository" -Headers $headers
    $baseBranch = [string]$repoInfo.default_branch
    if (!$baseBranch) { Stop-WithMessage 'شاخهٔ پیش‌فرض مخزن از GitHub دریافت نشد.' }
    Write-Ok "GitHub access confirmed; base branch: $baseBranch"

    $timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $branch = "ci/ryclient-build-$timestamp"
    $workDir = Join-Path $env:TEMP "RyClient-GHA-$timestamp"

    # Supply credentials to Git through process environment; never store them in the remote URL.
    $oldGitEnv.GIT_CONFIG_COUNT = $env:GIT_CONFIG_COUNT
    $oldGitEnv.GIT_CONFIG_KEY_0 = $env:GIT_CONFIG_KEY_0
    $oldGitEnv.GIT_CONFIG_VALUE_0 = $env:GIT_CONFIG_VALUE_0
    $basic = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("$($githubUser.login):$token"))
    $env:GIT_CONFIG_COUNT = '1'
    $env:GIT_CONFIG_KEY_0 = 'http.https://github.com/.extraheader'
    $env:GIT_CONFIG_VALUE_0 = "AUTHORIZATION: basic $basic"

    Write-Info 'دریافت نسخهٔ فعلی مخزن در یک پوشهٔ موقت...'
    & $gitExe clone --depth 1 --branch $baseBranch "https://github.com/$Repository.git" $workDir
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'Clone مخزن شکست خورد؛ دسترسی توکن و نام مخزن را بررسی کن.' }

    Invoke-Git $gitExe $workDir @('checkout', '-b', $branch)

    Write-Info 'کپی سورس به clone موقت (بدون target، node_modules، .git و فایل‌های محرمانه)...'
    $excludeDirs = @('.git', 'target', 'node_modules', '.wrangler', '.cache', '.idea', 'build', 'dist')
    $excludeFiles = @('.env', '.env.*', '*.pem', '*.key', 'id_rsa*', 'id_ed25519*', 'credentials.json', 'service-account*.json', '*.p12', '*.pfx')
    $roboArgs = @($source, $workDir, '/E', '/R:2', '/W:1', '/COPY:DAT', '/DCOPY:DAT', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XD') + $excludeDirs + @('/XF') + $excludeFiles
    & robocopy @roboArgs
    $roboCode = $LASTEXITCODE
    if ($roboCode -gt 7) { Stop-WithMessage "کپی فایل‌ها شکست خورد؛ Robocopy exit code: $roboCode" }

    $workflowDir = Join-Path $workDir '.github/workflows'
    New-Item -ItemType Directory -Path $workflowDir -Force | Out-Null
    $workflowPath = Join-Path $workflowDir $WorkflowFile
    Set-Content -LiteralPath $workflowPath -Value $workflow -Encoding UTF8

    # Reject accidentally included large files before staging.
    $largeFiles = Get-ChildItem -LiteralPath $workDir -Recurse -File -Force |
        Where-Object { $_.FullName -notmatch '[\\/]\.git[\\/]' -and $_.Length -gt 100MB }
    if ($largeFiles) {
        $names = ($largeFiles | Select-Object -First 5 | ForEach-Object { $_.FullName }) -join "`n"
        Stop-WithMessage "فایل بزرگ‌تر از محدودیت معمول GitHub پیدا شد؛ آن را جداگانه با Git LFS مدیریت کن:`n$names"
    }

    Invoke-Git $gitExe $workDir @('add', '-A')
    Invoke-Git $gitExe $workDir @('add', '-f', ".github/workflows/$WorkflowFile")
    & $gitExe -C $workDir diff --cached --quiet
    if ($LASTEXITCODE -eq 0) {
        Stop-WithMessage 'تغییری برای آپلود پیدا نشد؛ فایل‌های سورس را بررسی کن.'
    }

    Invoke-Git $gitExe $workDir @('config', 'user.name', 'RyClient GitHub Actions')
    Invoke-Git $gitExe $workDir @('config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    Invoke-Git $gitExe $workDir @('commit', '-m', 'Add RyClient GitHub Actions Windows build')

    Write-Info 'آپلود commit و Workflow به GitHub...'
    Invoke-Git $gitExe $workDir @('push', '-u', 'origin', $branch)
    Write-Ok "Source uploaded: $branch"

    $pullUrl = $null
    try {
        $prBody = @{
            title = 'RyClient: add GitHub-hosted Windows build'
            head = $branch
            base = $baseBranch
            body = "This branch uploads the current RyClient source and adds a Windows x64 GitHub Actions build. No local compilation is performed. Check the Actions run and download the artifact after it finishes."
            draft = $false
        } | ConvertTo-Json -Depth 5
        $pr = Invoke-GitHubApi -Method Post -Uri "$GitHubApi/repos/$Repository/pulls" -Headers $headers -Body $prBody
        $pullUrl = [string]$pr.html_url
        Write-Ok "Pull request created: $pullUrl"
    }
    catch {
        Write-Warn 'شاخه آپلود شد، اما ساخت Pull Request خودکار ممکن نشد (ممکن است دسترسی Pull requests نداده باشی یا PR از قبل وجود داشته باشد).'
    }

    Write-Host ''
    Write-Host 'UPLOAD COMPLETE' -ForegroundColor Green
    Write-Host "Branch: https://github.com/$Repository/tree/$branch"
    Write-Host "Actions: https://github.com/$Repository/actions/workflows/$WorkflowFile"
    if ($pullUrl) { Write-Host "Pull request: $pullUrl" }
    Write-Host ''
    Write-Host 'بیلد فقط روی GitHub Actions اجرا می‌شود. پس از سبز شدن workflow، فایل oneclient_app.exe و در صورت موفقیت installer را از بخش Artifacts دانلود کن.' -ForegroundColor Green
    Start-Process "https://github.com/$Repository/actions/workflows/$WorkflowFile"
}
catch {
    Write-Host ''
    Write-Host "اجرای اسکریپت متوقف شد: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'هیچ cargo build یا کامپایل محلی انجام نشده است.' -ForegroundColor Yellow
}
finally {
    foreach ($name in @('GIT_CONFIG_COUNT', 'GIT_CONFIG_KEY_0', 'GIT_CONFIG_VALUE_0')) {
        Remove-Item "Env:$name" -ErrorAction SilentlyContinue
    }
    foreach ($name in $oldGitEnv.Keys) {
        if ($null -ne $oldGitEnv[$name]) { Set-Item "Env:$name" $oldGitEnv[$name] }
    }
    $token = $null
    if ($workDir -and (Test-Path -LiteralPath $workDir)) {
        Remove-Item -LiteralPath $workDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Host ''
    Read-Host 'برای بستن پنجره Enter بزن' | Out-Null
}
