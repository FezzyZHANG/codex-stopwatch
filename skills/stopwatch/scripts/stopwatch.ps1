#requires -Version 7.3
# SPDX-License-Identifier: GPL-3.0-or-later
# Keep native arguments separate, including empty strings and literal quotes.
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$entry = Join-Path $PSScriptRoot 'stopwatch.py'
[string[]]$swArgs = $args

# PowerShell consumes an unquoted -- when calling another PowerShell script.
# pwsh -File and array splatting can pass it through unchanged.
if ($swArgs.Count -ge 2 -and $swArgs[0] -ceq 'run') {
    $index = 1
    while ($index -lt $swArgs.Count) {
        if ($swArgs[$index] -ceq '--then') { $index += 2 }
        elseif ($swArgs[$index] -clike '--then=*' -or $swArgs[$index] -ceq '--no-log') { $index++ }
        else { break }
    }
    if ($swArgs.Count -gt $index -and $swArgs[$index] -notlike '-*') {
        $swArgs = $swArgs[0..($index - 1)] + '--' + $swArgs[$index..($swArgs.Count - 1)]
    }
}

$launcher = Get-Command -Name py.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($launcher) {
    & $launcher.Source -3 -I -S -B -X utf8 $entry @swArgs
} else {
    $python = Get-Command -Name python.exe,python3.exe -CommandType Application -All -ErrorAction SilentlyContinue |
        Sort-Object -Stable -Property { $_.Source -like '*\Microsoft\WindowsApps\*' } |
        Select-Object -First 1
    if (-not $python) { throw 'Stopwatch requires Python 3.9 or newer.' }
    & $python.Source -I -S -B -X utf8 $entry @swArgs
}
exit $LASTEXITCODE
