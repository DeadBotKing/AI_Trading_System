[CmdletBinding()]
param(
 [string]$ModelPath = "E:\AISoftware\gemma3-4b-market-analyst-bf16.gguf",
 [string]$LlamaCliPath = "E:\AISoftware\llama.cpp\llama-cli.exe",
 [string]$CasesPath = "tests\model_quality\numeric_tests.json",
 [string]$OutputDir = "reports\model_benchmarks",
 [int]$RunsPerCase = 1, [int]$Threads = 8, [int]$Context = 1024, [int]$MaxTokens = 220
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not [IO.Path]::IsPathRooted($CasesPath)) { $CasesPath = Join-Path $root $CasesPath }
if (-not [IO.Path]::IsPathRooted($OutputDir)) { $OutputDir = Join-Path $root $OutputDir }
foreach ($p in @($ModelPath,$LlamaCliPath,$CasesPath)) { if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw "File not found: $p" } }
if ($RunsPerCase -lt 1 -or $Threads -lt 1) { throw "RunsPerCase and Threads must be positive." }
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$cases = Get-Content -LiteralPath $CasesPath -Raw -Encoding UTF8 | ConvertFrom-Json
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$results = [System.Collections.Generic.List[object]]::new()
foreach ($case in $cases) {
 for ($run=1; $run -le $RunsPerCase; $run++) {
  $prompt = "<start_of_turn>user`nYou are a strict financial data validation engine. Use only supplied values. Return one valid JSON object and no prose.`n$($case.prompt)`n<end_of_turn>`n<start_of_turn>model`n"
  $log = Join-Path $OutputDir ($stamp + "_" + $case.id + "_run" + $run + ".log")
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $output = & $LlamaCliPath -m $ModelPath -p $prompt -n $MaxTokens -c $Context -t $Threads -tb $Threads -b 128 -ub 64 -ngl 0 --single-turn 2>&1 | Out-String
  $exitCode = $LASTEXITCODE; $sw.Stop()
  [IO.File]::WriteAllText($log,$output,[Text.UTF8Encoding]::new($false))
  $jsonOk = $false; $matchOk = $false; $ptps = $null; $gtps = $null
  $m = [regex]::Match($output,"(?s)\{.*\}")
  if ($m.Success) { try { $obj = $m.Value | ConvertFrom-Json -ErrorAction Stop; $jsonOk=$true; $matchOk=$true; foreach ($prop in $case.expected.PSObject.Properties) { $actual=$obj.($prop.Name); if ($prop.Value -is [array]) { if ((ConvertTo-Json -InputObject @($actual) -Compress) -cne (ConvertTo-Json -InputObject @($prop.Value) -Compress)) {$matchOk=$false} } elseif ([string]$actual -cne [string]$prop.Value) {$matchOk=$false} } } catch {$jsonOk=$false;$matchOk=$false} }
  $perf=[regex]::Match($output,"Prompt:\s*([0-9.]+)\s*t/s\s*\|\s*Generation:\s*([0-9.]+)\s*t/s")
  if ($perf.Success) {$ptps=[double]::Parse($perf.Groups[1].Value,[Globalization.CultureInfo]::InvariantCulture);$gtps=[double]::Parse($perf.Groups[2].Value,[Globalization.CultureInfo]::InvariantCulture)}
  $results.Add([pscustomobject]@{case_id=$case.id;run=$run;exit_code=$exitCode;json_valid=$jsonOk;expected_fields_match=$matchOk;prompt_tps=$ptps;generation_tps=$gtps;wall_seconds=[math]::Round($sw.Elapsed.TotalSeconds,3);log=$log})
  Write-Host ("{0} #{1}: exit={2}, JSON={3}, expected={4}, prompt={5}, generation={6} tok/s" -f $case.id,$run,$exitCode,$jsonOk,$matchOk,$ptps,$gtps)
 }
}
$csv=Join-Path $OutputDir ("benchmark_" + $stamp + ".csv")
$results | Export-Csv -LiteralPath $csv -NoTypeInformation -Encoding UTF8
$passed=@($results | Where-Object {$_.exit_code -eq 0 -and $_.json_valid -and $_.expected_fields_match}).Count
$measured=@($results | Where-Object {$null -ne $_.generation_tps})
Write-Host "`nRuns: $($results.Count); full passes: $passed/$($results.Count)"
if ($measured.Count -gt 0) { Write-Host ("Mean prompt: {0:N2} tok/s; mean generation: {1:N2} tok/s" -f (($measured|Measure-Object prompt_tps -Average).Average),(($measured|Measure-Object generation_tps -Average).Average)) }
Write-Host "CSV: $csv"
if ($passed -ne $results.Count) { exit 2 }