param(
    [ValidateRange(1, 2)]
    [int]$Workers = 2,
    [string]$AfterIntegratedRun = ''
)

# A process-scoped execution request prevents automatic sleep while real JWTs
# are under test. It neither changes the power plan nor keeps the screen on.
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'The repository backend virtual environment is required.'
}
$runDirectory = Join-Path $projectRoot 'scripts/dev/.local-run'
New-Item -ItemType Directory -Path $runDirectory -Force | Out-Null
if ($AfterIntegratedRun -and $AfterIntegratedRun -notmatch '^[a-zA-Z0-9_-]+$') {
    throw 'The prerequisite must be a local validation run label.'
}
foreach ($suffix in @('exit', 'pytest.exit', 'power.json')) {
    $staleReceipt = Join-Path $runDirectory ('afs-local-backend-serial.' + $suffix)
    Remove-Item -LiteralPath $staleReceipt -Force -ErrorAction SilentlyContinue
}

Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class AfsValidationExecutionState {
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@ -ErrorAction Stop

$previousState = [AfsValidationExecutionState]::SetThreadExecutionState([uint32]2147483649)
$previousDebug = [Environment]::GetEnvironmentVariable('DEBUG', 'Process')
$previousPythonPath = [Environment]::GetEnvironmentVariable('PYTHONPATH', 'Process')
$receipt = [ordered]@{
    started_utc = [datetime]::UtcNow.ToString('o')
    automatic_sleep_request_accepted = ($previousState -ne 0)
    power_plan_changed = $false
    display_required = $false
    workers = $Workers
    pytest_ran = $false
}
$validationExit = 1
$pytestExit = $null
try {
    if ($AfterIntegratedRun) {
        $prerequisite = Join-Path $runDirectory ($AfterIntegratedRun + '.exit')
        $deadline = [datetime]::UtcNow.AddMinutes(30)
        while (-not (Test-Path -LiteralPath $prerequisite)) {
            if ([datetime]::UtcNow -gt $deadline) { throw 'Integrated validation did not finish within the bounded wait.' }
            Start-Sleep -Seconds 1
        }
        $prerequisiteExit = [int](Get-Content -LiteralPath $prerequisite -Raw).Trim()
        $receipt['integrated_prerequisite'] = $AfterIntegratedRun
        $receipt['integrated_prerequisite_exit'] = $prerequisiteExit
        if ($prerequisiteExit -ne 0) { throw 'Integrated validation failed; backend validation was not started.' }
    }
    $env:DEBUG = 'false'
    $env:PYTHONPATH = Join-Path $projectRoot 'backend'
    Push-Location -LiteralPath $projectRoot
    try {
        $receipt['pytest_ran'] = $true
        $receipt['pytest_started_utc'] = [datetime]::UtcNow.ToString('o')
        & $pythonPath -m pytest -c backend/pyproject.toml tests -n $Workers -v --tb=short *> (Join-Path $runDirectory 'afs-local-backend-serial.log')
        if ($null -eq $LASTEXITCODE) { throw 'pytest did not return an exit code.' }
        $pytestExit = $LASTEXITCODE
        $validationExit = $pytestExit
    }
    finally {
        Pop-Location
    }
}
finally {
    $restoreState = if ($previousState -ne 0) { $previousState } else { [uint32]2147483648 }
    $restored = [AfsValidationExecutionState]::SetThreadExecutionState($restoreState)
    [Environment]::SetEnvironmentVariable('DEBUG', $previousDebug, 'Process')
    [Environment]::SetEnvironmentVariable('PYTHONPATH', $previousPythonPath, 'Process')
    $receipt['finished_utc'] = [datetime]::UtcNow.ToString('o')
    $receipt['execution_state_restored'] = ($restored -ne 0)
    $receipt['pytest_exit_code'] = $pytestExit
    if ($restored -eq 0) { $validationExit = 1 }
    $receipt['wrapper_exit_code'] = $validationExit
    $receipt | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $runDirectory 'afs-local-backend-serial.power.json')
    Set-Content (Join-Path $runDirectory 'afs-local-backend-serial.exit') $validationExit
    if ($null -ne $pytestExit) {
        Set-Content (Join-Path $runDirectory 'afs-local-backend-serial.pytest.exit') $pytestExit
    }
}
Get-Content (Join-Path $runDirectory 'afs-local-backend-serial.log') -Tail 14
exit $validationExit
