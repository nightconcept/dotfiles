# Supervisor for the Forgejo runner, started at boot by the ForgejoRunner scheduled task.
# It never exits on a recoverable problem: it waits and polls the provisioning share instead,
# so a late or changed connection.yml takes effect within about a minute without a reboot.
$ErrorActionPreference = 'Stop'
$runnerDirectory = 'C:\ForgejoRunner'
$share = '\\host.lan\Data'
$pollSeconds = 30
$restartDelaySeconds = 15
Set-Location $runnerDirectory

function Write-Log([string]$message) {
    # Never pass credentials or connection.yml contents to this function.
    $line = '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $message
    Write-Host $line
    try {
        $logFile = "$runnerDirectory\run.log"
        if ((Test-Path $logFile) -and (Get-Item $logFile).Length -gt 1MB) {
            Move-Item $logFile "$logFile.old" -Force
        }
        Add-Content -Path $logFile -Value $line
    } catch { }
}

function Get-Connection {
    # Returns the connection text, or $null while it is missing, empty or incomplete.
    $connection = Get-Content "$share\connection.yml" -Raw -ErrorAction Stop
    if ([string]::IsNullOrWhiteSpace($connection)) { return $null }
    foreach ($key in 'url', 'uuid', 'token') {
        if ($connection -notmatch "(?m)^\s*${key}:\s*\S+") { return $null }
    }
    if ($connection -match 'YOUR-RUNNER-') { return $null }
    return $connection
}

function Get-TextHash([string]$text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text))) }
    finally { $sha.Dispose() }
}

function Install-BuildTools {
    # tools.done records the package list; changing the list reinstalls on existing VMs.
    # unzip: jdx/mise-action extracts mise with it.
    $packages = @('git', 'powershell-core', 'nodejs-lts', 'unzip')
    $wanted = $packages -join ' '
    $marker = "$runnerDirectory\tools.done"
    if ((Test-Path $marker) -and ((Get-Content $marker -Raw) -as [string]).Trim() -eq $wanted) { return }
    if (-not (Get-Command choco.exe -ErrorAction SilentlyContinue)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $installer = Invoke-WebRequest -UseBasicParsing 'https://community.chocolatey.org/install.ps1'
        Invoke-Expression $installer.Content
    }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    & choco.exe install @packages --yes --no-progress --limit-output
    if ($LASTEXITCODE -notin @(0, 1641, 3010)) { throw 'Build tool installation failed' }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    & git.exe config --system core.longpaths true
    Set-Content -Path $marker -Value $wanted
}

$runner = $null
$appliedHash = $null
$waitingReason = $null

while ($true) {
    try {
        if (-not (Test-Path "$share\forgejo-runner.exe")) { throw 'WAIT:Provisioning share is unavailable' }

        # Stage the newest launcher for the next start. It is never copied over the running script.
        if ((Get-FileHash "$share\run.ps1").Hash -ne (Get-FileHash "$runnerDirectory\run.ps1").Hash) {
            Copy-Item "$share\run.ps1" "$runnerDirectory\run.ps1.new" -Force
            Move-Item "$runnerDirectory\run.ps1.new" "$runnerDirectory\run.ps1" -Force
            Write-Log 'Updated run.ps1 from the share; it applies at the next task start'
        }

        $connection = Get-Connection
        if ($null -eq $connection) { throw 'WAIT:connection.yml is empty or incomplete; populate it on the host' }
        $waitingReason = $null
        $connectionHash = Get-TextHash $connection

        if ($runner -and -not $runner.HasExited -and $connectionHash -ne $appliedHash) {
            Write-Log 'connection.yml changed; restarting the runner'
            Stop-Process -Id $runner.Id -Force
            $runner.WaitForExit(30000) | Out-Null
        }

        if ($runner -and $runner.HasExited) {
            Write-Log "Runner exited with code $($runner.ExitCode); restarting in $restartDelaySeconds s"
            $runner = $null
            Start-Sleep -Seconds $restartDelaySeconds
        }

        if (-not $runner) {
            Copy-Item "$share\forgejo-runner.exe" "$runnerDirectory\forgejo-runner.exe" -Force
            $configuration = (Get-Content "$share\config.yml" -Raw) + "`n" + $connection
            [IO.File]::WriteAllText("$runnerDirectory\config.yml", $configuration, (New-Object Text.UTF8Encoding($false)))
            Install-BuildTools
            $runner = Start-Process -FilePath "$runnerDirectory\forgejo-runner.exe" -ArgumentList 'daemon', '--config', "$runnerDirectory\config.yml" -RedirectStandardOutput "$runnerDirectory\runner.out.log" -RedirectStandardError "$runnerDirectory\runner.err.log" -PassThru
            $appliedHash = $connectionHash
            Write-Log "Runner started (pid $($runner.Id))"
        }
    } catch {
        $message = $_.Exception.Message
        if ($message.StartsWith('WAIT:')) {
            $message = $message.Substring(5)
            # Log a waiting reason once, not every poll.
            if ($message -ne $waitingReason) { Write-Log "Waiting: $message"; $waitingReason = $message }
        } else {
            Write-Log "Error: $message; retrying in $pollSeconds s"
        }
    }
    Start-Sleep -Seconds $pollSeconds
}
