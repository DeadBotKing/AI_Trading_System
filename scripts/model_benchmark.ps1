[CmdletBinding()]
param(
    [string]$ModelPath = "E:\AISoftware\gemma3-4b-market-analyst-bf16.gguf",
    [string]$LlamaCliPath = "E:\AISoftware\llama.cpp\llama-cli.exe",
    [string]$CasesPath = "tests\model_quality\numeric_tests.json",
    [string]$GrammarPath = "tests\model_quality\numeric_response.gbnf",
    [string]$OutputDir = "reports\model_benchmarks",
    [int]$RunsPerCase = 1,
    [int]$Threads = 8,
    [int]$Context = 1024,
    [int]$MaxTokens = 220
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not [IO.Path]::IsPathRooted($CasesPath)) { $CasesPath = Join-Path $root $CasesPath }
if (-not [IO.Path]::IsPathRooted($OutputDir)) { $OutputDir = Join-Path $root $OutputDir }

if (-not [IO.Path]::IsPathRooted($GrammarPath)) { $GrammarPath = Join-Path $root $GrammarPath }

foreach ($path in @($ModelPath, $LlamaCliPath, $CasesPath, $GrammarPath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "File not found: $path" }
}
if ($RunsPerCase -lt 1 -or $Threads -lt 1) { throw "RunsPerCase and Threads must be positive." }

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

# Windows PowerShell 5.1 ConvertFrom-Json can emit a JSON array as one
# pipeline object. Explicitly enumerate its members to avoid a nested
# System.Object[] being treated as one test case.
$caseJson = Get-Content -LiteralPath $CasesPath -Raw
$parsedCases = ConvertFrom-Json -InputObject $caseJson -ErrorAction Stop
$cases = [System.Collections.Generic.List[object]]::new()
foreach ($item in $parsedCases) {
    if ($null -eq $item -or [string]::IsNullOrWhiteSpace([string]$item.id)) {
        throw "Every test case must have a non-empty string 'id'."
    }
    $cases.Add($item)
}
if ($cases.Count -eq 0) { throw "No test cases were loaded from: $CasesPath" }

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$results = [System.Collections.Generic.List[object]]::new()

foreach ($case in $cases) {
    for ($run = 1; $run -le $RunsPerCase; $run++) {
        $prompt = "<start_of_turn>user`nYou are a strict financial data validation engine. Compare the supplied decimal values directly and exactly. Do not infer values from trend names. Return only the requested JSON object. The output format is constrained; focus on selecting the correct comparisons and ordering labels.`n$($case.prompt)`n<end_of_turn>`n<start_of_turn>model`n"
        $safeCaseId = [regex]::Replace([string]$case.id, '[^A-Za-z0-9_-]', '_')
        $log = Join-Path $OutputDir ("{0}_{1}_run{2}.log" -f $stamp, $safeCaseId, $run)
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $output = & $LlamaCliPath -m $ModelPath -p $prompt -n $MaxTokens -c $Context -t $Threads -tb $Threads -b 128 -ub 64 -ngl 0 --temp 0 --seed 42 --grammar-file $GrammarPath --single-turn 2>&1 | Out-String
        $exitCode = $LASTEXITCODE
        $sw.Stop()
        [IO.File]::WriteAllText($log, $output, [Text.UTF8Encoding]::new($false))

        $jsonOk = $false
        $schemaOk = $false
        $comparisonsMatch = $false
        $orderingMatch = $false
        $rawJsonOnly = $false
        $missingKeys = ""
        $invalidFields = ""
        $actualObject = $null
        $candidate = $null

        # Isolate model output while ignoring llama.cpp's startup banner and perf footer.
        # llama-cli build b13793 prints the user prompt but may omit the model-turn marker.
        $modelMatch = [regex]::Match($output, '(?s)<start_of_turn>model\s*(.*?)\s*\[ Prompt:')
        if ($modelMatch.Success) {
            $modelText = $modelMatch.Groups[1].Value.Trim()
        } else {
            $jsonResponseMatch = [regex]::Match(
                $output,
                '(?s)(\{\s*"price_vs_ema50".*?\})\s*\[ Prompt:'
            )
            $modelText = if ($jsonResponseMatch.Success) { $jsonResponseMatch.Groups[1].Value.Trim() } else { "" }
        }

        # Accept a fenced JSON object for parsing, but score raw_json_only separately.
        $fenced = [regex]::Match($modelText, '(?s)^\s*```(?:json)?\s*(\{.*?\})\s*```\s*$')
        if ($fenced.Success) {
            $candidate = $fenced.Groups[1].Value.Trim()
        } else {
            $plain = [regex]::Match($modelText, '(?s)^\s*(\{.*\})\s*$')
            if ($plain.Success) { $candidate = $plain.Groups[1].Value.Trim() }
        }

        if ($candidate) {
            try {
                $actualObject = ConvertFrom-Json -InputObject $candidate -ErrorAction Stop
                $jsonOk = ($null -ne $actualObject -and $actualObject -isnot [array])
                if ($jsonOk) {
                    $rawJsonOnly = ($modelText -ceq $candidate)
                    $requiredKeys = @("price_vs_ema50", "price_vs_ema200", "ema50_vs_ema200", "ordering_high_to_low")
                    $actualKeys = @($actualObject.PSObject.Properties.Name)
                    $missing = @($requiredKeys | Where-Object { $_ -notin $actualKeys })
                    $extra = @($actualKeys | Where-Object { $_ -notin $requiredKeys })
                    $badTypes = @()

                    foreach ($key in @("price_vs_ema50", "price_vs_ema200", "ema50_vs_ema200")) {
                        if ($key -notin $actualKeys -or $actualObject.$key -isnot [string]) {
                            $badTypes += $key
                        }
                    }
                    if ("ordering_high_to_low" -notin $actualKeys -or $actualObject.ordering_high_to_low -isnot [array]) {
                        $badTypes += "ordering_high_to_low"
                    }

                    $missingKeys = ($missing + $(if ($extra.Count) { "unexpected:" + ($extra -join ",") } else { @() })) -join ";"
                    $invalidFields = $badTypes -join ";"
                    $schemaOk = ($missing.Count -eq 0 -and $extra.Count -eq 0 -and $badTypes.Count -eq 0)

                    $comparisonFailures = @()
                    foreach ($key in @("price_vs_ema50", "price_vs_ema200", "ema50_vs_ema200")) {
                        if ($key -notin $actualKeys -or [string]$actualObject.$key -cne [string]$case.expected.$key) {
                            $comparisonFailures += $key
                        }
                    }
                    $comparisonsMatch = ($comparisonFailures.Count -eq 0)

                    $expectedOrder = @($case.expected.ordering_high_to_low)
                    $actualOrder = @()
                    if ($actualObject.ordering_high_to_low -is [array]) {
                        $actualOrder = @($actualObject.ordering_high_to_low)
                    }
                    $orderingMatch = ($actualObject.ordering_high_to_low -is [array] -and (($actualOrder -join "|") -ceq ($expectedOrder -join "|")))
                    if ($comparisonFailures.Count) {
                        $invalidFields = (@($invalidFields -split ";" | Where-Object { $_ }) + $comparisonFailures) -join ";"
                    }
                }
            } catch {
                $jsonOk = $false
                $schemaOk = $false
            }
        }

        $perf = [regex]::Match($output, "Prompt:\s*([0-9.]+)\s*t/s\s*\|\s*Generation:\s*([0-9.]+)\s*t/s")
        $promptTps = $null
        $generationTps = $null
        if ($perf.Success) {
            $promptTps = [double]::Parse($perf.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture)
            $generationTps = [double]::Parse($perf.Groups[2].Value, [Globalization.CultureInfo]::InvariantCulture)
        }

        $fullPass = ($exitCode -eq 0 -and $jsonOk -and $schemaOk -and $comparisonsMatch -and $orderingMatch -and $rawJsonOnly)
        $results.Add([pscustomobject]@{
            case_id = [string]$case.id
            run = $run
            exit_code = $exitCode
            json_valid = $jsonOk
            schema_valid = $schemaOk
            comparisons_match = $comparisonsMatch
            ordering_match = $orderingMatch
            raw_json_only = $rawJsonOnly
            full_pass = $fullPass
            missing_or_extra_keys = $missingKeys
            invalid_fields = $invalidFields
            prompt_tps = $promptTps
            generation_tps = $generationTps
            wall_seconds = [math]::Round($sw.Elapsed.TotalSeconds, 3)
            log = $log
        })

        Write-Host ("{0} #{1}: JSON={2}; schema={3}; comparisons={4}; ordering={5}; raw_json={6}; prompt={7}; generation={8} tok/s" -f [string]$case.id, $run, $jsonOk, $schemaOk, $comparisonsMatch, $orderingMatch, $rawJsonOnly, $promptTps, $generationTps)
    }
}

$csv = Join-Path $OutputDir ("benchmark_" + $stamp + ".csv")
$results | Export-Csv -LiteralPath $csv -NoTypeInformation -Encoding UTF8
$passed = @($results | Where-Object { $_.full_pass }).Count
$measured = @($results | Where-Object { $null -ne $_.generation_tps })

Write-Host "`nRuns: $($results.Count); full passes: $passed/$($results.Count)"
Write-Host ("JSON valid: {0}/{1}; schema valid: {2}/{1}; comparisons correct: {3}/{1}; ordering correct: {4}/{1}; raw JSON only: {5}/{1}" -f
    @($results | Where-Object json_valid).Count,
    $results.Count,
    @($results | Where-Object schema_valid).Count,
    @($results | Where-Object comparisons_match).Count,
    @($results | Where-Object ordering_match).Count,
    @($results | Where-Object raw_json_only).Count)
if ($measured.Count -gt 0) {
    $meanPrompt = ($measured | Measure-Object prompt_tps -Average).Average
    $meanGeneration = ($measured | Measure-Object generation_tps -Average).Average
    Write-Host ("Mean prompt: {0:N2} tok/s; mean generation: {1:N2} tok/s" -f $meanPrompt, $meanGeneration)
}
Write-Host "CSV: $csv"
if ($passed -ne $results.Count) { exit 2 }
