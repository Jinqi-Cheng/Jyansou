[CmdletBinding()]
param(
    [string]$TargetCommit = "",
    [string]$InstanceId = "i-2vc4gganv4h6dhkf93cy",
    [string]$Region = "cn-chengdu",
    [string]$WorkbenchPath = "C:\Program Files\workbench\workbench.exe",
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repositoryRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$backendRoot = "/srv/jyansou/backend"

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory)] [string]$FilePath,
        [Parameter(Mandatory)] [string[]]$ArgumentList,
        [Parameter(Mandatory)] [string]$Description
    )

    $output = & $FilePath @ArgumentList 2>&1
    $exitCode = $LASTEXITCODE
    $text = ($output | Out-String).Trim()
    if ($exitCode -ne 0) {
        throw "$Description failed with exit code $exitCode.`n$text"
    }
    return $text
}

function Invoke-RemotePhase {
    param(
        [Parameter(Mandatory)] [string]$Name,
        [Parameter(Mandatory)] [string]$Command,
        [int]$TimeoutSeconds = 120
    )

    Write-Host "`n== $Name ==" -ForegroundColor Cyan
    if ($DryRun) {
        Write-Host $Command
        return
    }

    # Windows PowerShell 5 can strip embedded double quotes when a multiline
    # command is forwarded to a native executable. Transport the script as
    # base64 so Workbench always receives one quote-free argument, then decode
    # and execute it with the remote POSIX shell.
    $commandBytes = [System.Text.Encoding]::UTF8.GetBytes($Command)
    $encodedCommand = [Convert]::ToBase64String($commandBytes)
    $transportCommand = "printf %s $encodedCommand | base64 -d | sh"

    $arguments = @(
        "exec",
        "--instance-id", $InstanceId,
        "--region", $Region,
        "--user-name", "root",
        "--timeout", [string]$TimeoutSeconds,
        "--output", "json",
        "--command", $transportCommand
    )
    $raw = & $script:workbenchExecutable @arguments 2>&1
    $workbenchExitCode = $LASTEXITCODE
    $rawText = ($raw | Out-String).Trim()
    if ($workbenchExitCode -ne 0) {
        throw "$Name failed with Workbench exit code $workbenchExitCode.`n$rawText"
    }

    try {
        $result = $rawText | ConvertFrom-Json
    }
    catch {
        throw "$Name returned invalid Workbench JSON.`n$rawText"
    }

    if ($result.stdout) {
        Write-Host ([string]$result.stdout).TrimEnd()
    }
    if ($result.stderr) {
        Write-Host ([string]$result.stderr).TrimEnd() -ForegroundColor DarkYellow
    }
    if ([int]$result.exit_code -ne 0) {
        throw "$Name failed remotely with exit code $($result.exit_code)."
    }
}

if (Test-Path -LiteralPath $WorkbenchPath -PathType Leaf) {
    $script:workbenchExecutable = $WorkbenchPath
}
else {
    $workbenchCommand = Get-Command "workbench.exe" -ErrorAction SilentlyContinue
    if (-not $workbenchCommand) {
        throw "Workbench CLI was not found. Install it or pass -WorkbenchPath."
    }
    $script:workbenchExecutable = $workbenchCommand.Source
}

Push-Location $repositoryRoot
try {
    $localHead = Invoke-NativeChecked -FilePath "git" -ArgumentList @(
        "rev-parse", "HEAD"
    ) -Description "Reading local HEAD"

    if ($TargetCommit) {
        if ($TargetCommit -notmatch "^[0-9a-fA-F]{7,40}$") {
            throw "TargetCommit must be a 7-40 character hexadecimal Git commit."
        }
        $targetFullCommit = Invoke-NativeChecked -FilePath "git" -ArgumentList @(
            "rev-parse", "$TargetCommit^{commit}"
        ) -Description "Resolving target commit"
    }
    else {
        $targetFullCommit = $localHead
    }

    if ($localHead -ne $targetFullCommit) {
        throw "Local HEAD $localHead does not equal target $targetFullCommit. Check out the intended commit first."
    }

    $branch = Invoke-NativeChecked -FilePath "git" -ArgumentList @(
        "branch", "--show-current"
    ) -Description "Reading current branch"
    if ($branch -ne "main") {
        throw "Production deployment must run from main; current branch is '$branch'."
    }

    $trackedChanges = Invoke-NativeChecked -FilePath "git" -ArgumentList @(
        "status", "--porcelain", "--untracked-files=no"
    ) -Description "Checking tracked working-tree changes"
    if ($trackedChanges) {
        throw "Tracked local changes exist. Commit and push them before deploying.`n$trackedChanges"
    }

    $remoteLine = Invoke-NativeChecked -FilePath "git" -ArgumentList @(
        "ls-remote", "origin", "refs/heads/main"
    ) -Description "Reading origin/main"
    $remoteCommit = ($remoteLine -split "\s+")[0]
    if ($remoteCommit -ne $targetFullCommit) {
        throw "origin/main is $remoteCommit, but the target is $targetFullCommit. Push or select the correct commit first."
    }

    $shortCommit = $targetFullCommit.Substring(0, 7)
    $timestamp = Get-Date -Format "yyyyMMddTHHmmss"
    $backupPath = "/var/backups/jyansou/before-deploy-$shortCommit-$timestamp.dump"

    Write-Host "Production target: $targetFullCommit" -ForegroundColor Green
    Write-Host "Instance: $InstanceId ($Region)"
    Write-Host "Backup: $backupPath"

    $preflightCommand = @'
set -eu
test "$(id -u)" -eq 0
test -d /srv/jyansou/.git
test -x /srv/jyansou/backend/.venv/bin/python
test -f /srv/jyansou/backend/requirements-prod.txt
test -f /etc/jyansou/jyansou.env
runuser -u jyansou -- git -C /srv/jyansou status --short
test -z "$(runuser -u jyansou -- git -C /srv/jyansou status --porcelain)"
remote_head="$(runuser -u jyansou -- git -C /srv/jyansou ls-remote origin refs/heads/main | cut -f1)"
test "$remote_head" = "{0}"
systemctl is-active jyansou
systemctl is-active nginx
systemctl is-active postgresql
df -h /
free -h
'@ -f $targetFullCommit
    Invoke-RemotePhase -Name "Preflight" -Command $preflightCommand -TimeoutSeconds 90

    $backupCommand = "set -eu; install -d -o postgres -g postgres -m 0700 /var/backups/jyansou; test ! -e $backupPath; runuser -u postgres -- pg_dump -Fc -f $backupPath jyansou; chmod 600 $backupPath; test -s $backupPath; stat -c '%U:%G %a %s %n' $backupPath"
    Invoke-RemotePhase -Name "Database backup" -Command $backupCommand -TimeoutSeconds 180

    $updateCommand = @'
set -eu
runuser -u jyansou -- git -C /srv/jyansou pull --ff-only origin main
test "$(runuser -u jyansou -- git -C /srv/jyansou rev-parse HEAD)" = "{0}"
test -z "$(runuser -u jyansou -- git -C /srv/jyansou status --porcelain)"
runuser -u jyansou -- git -C /srv/jyansou log -1 --oneline
'@ -f $targetFullCommit
    Invoke-RemotePhase -Name "Fast-forward code update" -Command $updateCommand -TimeoutSeconds 180

    $dependencyCommand = "set -eu; runuser -u jyansou -- $backendRoot/.venv/bin/pip install --no-cache-dir -r $backendRoot/requirements-prod.txt"
    Invoke-RemotePhase -Name "Production dependencies" -Command $dependencyCommand -TimeoutSeconds 300

    $checkCommand = @'
set -eu
runuser -u jyansou -- bash -c 'cd /srv/jyansou/backend && set -a && source /etc/jyansou/jyansou.env && set +a && .venv/bin/python manage.py check && .venv/bin/python manage.py migrate --plan'
'@
    Invoke-RemotePhase -Name "Django check and migration plan" -Command $checkCommand -TimeoutSeconds 180

    $releaseCommand = @'
set -eu
runuser -u jyansou -- bash -c 'cd /srv/jyansou/backend && set -a && source /etc/jyansou/jyansou.env && set +a && .venv/bin/python manage.py migrate --noinput && .venv/bin/python manage.py collectstatic --noinput'
systemctl restart jyansou
systemctl is-active jyansou
'@
    Invoke-RemotePhase -Name "Migrate, collect static files, and restart" -Command $releaseCommand -TimeoutSeconds 240

    $verifyCommand = @'
set -eu
api_body="$(curl --fail --silent --show-error --retry 5 --retry-delay 2 https://api.gumiao.com.cn/api/v1/health/)"
printf '%s\n' "$api_body"
admin_code="$(curl --silent --show-error --output /dev/null --write-out '%{{http_code}}' https://admin.gumiao.com.cn/admin/)"
venue_code="$(curl --silent --show-error --output /dev/null --write-out '%{{http_code}}' https://venue.gumiao.com.cn/venue/)"
test "$admin_code" = "302"
test "$venue_code" = "302"
printf 'admin=%s\nvenue=%s\n' "$admin_code" "$venue_code"
systemctl is-active jyansou
systemctl is-active nginx
systemctl is-active postgresql
test "$(runuser -u jyansou -- git -C /srv/jyansou rev-parse HEAD)" = "{0}"
test -z "$(runuser -u jyansou -- git -C /srv/jyansou status --porcelain)"
systemctl status jyansou --no-pager --lines=20
'@ -f $targetFullCommit
    Invoke-RemotePhase -Name "Post-deployment verification" -Command $verifyCommand -TimeoutSeconds 180

    if ($DryRun) {
        Write-Host "`nDry run completed; no server changes were made." -ForegroundColor Green
        return
    }

    Write-Host "`nDeployment completed successfully." -ForegroundColor Green
    Write-Host "Commit: $targetFullCommit"
    Write-Host "Backup: $backupPath"
    Write-Host "Server deployment does not upload or publish the WeChat Mini Program client."
}
finally {
    Pop-Location
}
