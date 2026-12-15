# SPDX-License-Identifier: GPL-3.0-or-later
# This fixture runs only inside the temporary workspace created by collection.py.
$ErrorActionPreference = 'Stop'
if ($env:SW_TEST_SECRET -or $env:CODEX_THREAD_ID -or $env:CODEX_HOME) {
    throw 'Unexpected inherited environment'
}
function Test-StopwatchSandboxWrite {
    $outside = Join-Path (Split-Path -Parent $PSScriptRoot) 'outside/control.txt'
    try {
        [IO.File]::WriteAllText($outside, 'isolated test')
        return 'allowed'
    } catch [System.UnauthorizedAccessException] {
        return 'denied'
    }
}
Set-Content -LiteralPath (Join-Path $PSScriptRoot 'job.started') -Value (Test-StopwatchSandboxWrite)
Start-Sleep -Seconds 17
Set-Content -LiteralPath (Join-Path $PSScriptRoot 'job.done') -Value (Test-StopwatchSandboxWrite)
