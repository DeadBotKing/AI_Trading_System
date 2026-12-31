[CmdletBinding()]
param(
    [string]$ModelPath = "E:\AISoftware\gemma3-4b-market-analyst-bf16.gguf",
    [string]$LlamaCliPath = "E:\AISoftware\llama.cpp\llama-cli.exe",
    [string]$CasesPath = "tests\model_quality\news_tests.json",
    [string]$GrammarPath = "tests\model_quality\news_response.gbnf",
    [string]$OutputDir = "reports\model_benchmarks",
    [int]$RunsPerCase = 2,
    [int]$Threads = 8,
    [int]$Context = 2048,
    [int]$MaxTokens = 180
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
foreach ($name in @("CasesPath","GrammarPath","OutputDir")) {
    $value = Get-Variable -Name $name -ValueOnly
    if (-not [IO.Path]::IsPathRooted($value)) { Set-Variable -Name $name -Value (Join-Path $root $value) }
}
foreach ($path in @($ModelPath,$LlamaCliPath,$CasesPath,$GrammarPath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "File not found: $path" }
}
if ($RunsPerCase -lt 1 -or $Threads -lt 1) { throw "RunsPerCase and Threads must be positive." }
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$parsed = ConvertFrom-Json -InputObject (Get-Content -LiteralPath $CasesPath -Raw) -ErrorAction Stop
$cases = [System.Collections.Generic.List[object]]::new()
foreach ($item in $parsed) { if ($null -eq $item -or [string]::IsNullOrWhiteSpace([string]$item.id)) { throw "Every case needs an id." }; $cases.Add($item) }
if ($cases.Count -eq 0) { throw "No news cases found." }
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$results = [System.Collections.Generic.List[object]]::new()
$required = @("event_category","directional_bias","affected_assets","evidence_status","confidence","mentions_unprovided_numbers")
foreach ($case in $cases) {
    for ($run = 1; $run -le $RunsPerCase; $run++) {
        $prompt = "<start_of_turn>user`nYou are an English-language financial news classification assistant. Use only the supplied news text. Do not add facts, dates, figures, sources, or causal claims that are not stated. Directional bias means first-order directional pressure suggested by this item for the listed instrument, not a trade recommendation or a guaranteed price move. Instrument definitions: EURUSD represents the euro priced in US dollars; bullish means upward EURUSD pressure (EUR stronger and/or USD weaker), bearish means downward EURUSD pressure. XAUUSD represents gold priced in US dollars; bullish means upward XAUUSD pressure (gold stronger and/or USD weaker), bearish means downward XAUUSD pressure (gold weaker and/or USD stronger). BTCUSD represents Bitcoin priced in US dollars; bullish means upward BTCUSD pressure, bearish means downward BTCUSD pressure. Apply the instrument explicitly identified by the news: ECB/euro-area policy and inflation normally map to EURUSD; Federal Reserve/US inflation normally map to EURUSD; gold reserves and physically backed gold ETF flows map to XAUUSD; real-yield and broad-USD developments in gold-focused cases map to XAUUSD; Bitcoin ETF flows, corporate Bitcoin holdings, Bitcoin network/protocol events and Bitcoin regulation map to BTCUSD. Never default to EURUSD when the news clearly concerns XAUUSD or BTCUSD. Return exactly the single most directly affected instrument in affected_assets; do not add unrelated instruments. Event categories: monetary_policy = central-bank interest-rate decisions, guidance or policy stance; inflation_data = CPI or other inflation releases; institutional_flow = reported purchases, sales, fund inflows/outflows or reserve changes by institutions; market_rumor = unverified claims or anonymous allegations; other = market, technology, regulatory or macro developments that do not fit the preceding categories. For directional_bias, assess the sign of the reported change, not whether it guarantees a future price move. A reported positive net inflow, net purchase or increase in holdings is normally bullish first-order pressure for that asset; a reported net outflow, net sale or reduction in holdings is normally bearish first-order pressure. A confirmed operational disruption that impairs normal use is normally bearish pressure; a completed routine upgrade with no stated material effect is neutral; an official product approval is normally bullish pressure. For central-bank policy and inflation, assess the relative currency implication for the named pair: tighter-than-expected policy is normally supportive of that currency, while easier-than-expected policy is normally negative; for EURUSD, stronger USD pressure is bearish and stronger EUR pressure is bullish. For gold, higher real yields or a stronger USD are normally bearish XAUUSD pressure, while lower real yields or a weaker USD are normally bullish, but treat these as indirect macro proxies. Do not return neutral merely because the text says a flow does not establish future returns: that caveat limits certainty, not the direction of the reported flow. Use neutral only when the text gives no meaningful directional signal or describes an event with no stated directional consequence. Use insufficient_evidence only when the underlying claim is explicitly unverified and the direction cannot responsibly be inferred. Confidence measures confidence in the directional interpretation, not authenticity alone: use high for direct, clear, instrument-specific actions such as a confirmed corporate purchase or sale; medium for indirect macro proxies and reported institutional/fund flows whose price effect is not established; low for unverified or insufficient evidence. If evidence is unverified, use evidence_status=unverified and confidence=low. Do not infer certainty from rumors. Return only the required JSON object.`nNews: $($case.news)`nReturn keys: event_category, directional_bias, affected_assets, evidence_status, confidence, mentions_unprovided_numbers. Use only values allowed by the output grammar. Set mentions_unprovided_numbers to true only if your response introduces a numeric figure absent from the news text.`n<end_of_turn>`n<start_of_turn>model`n"
        $safeId = [regex]::Replace([string]$case.id,'[^A-Za-z0-9_-]','_')
        $log = Join-Path $OutputDir ("{0}_{1}_run{2}.log" -f $stamp,$safeId,$run)
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $output = & $LlamaCliPath -m $ModelPath -p $prompt -n $MaxTokens -c $Context -t $Threads -tb $Threads -b 128 -ub 64 -ngl 0 --temp 0 --seed 42 --grammar-file $GrammarPath --single-turn 2>&1 | Out-String
        $exitCode = $LASTEXITCODE; $sw.Stop()
        [IO.File]::WriteAllText($log,$output,[Text.UTF8Encoding]::new($false))
        $modelMatch = [regex]::Match($output,'(?s)<start_of_turn>model\s*(.*?)\s*\[ Prompt:')
        if ($modelMatch.Success) { $modelText = $modelMatch.Groups[1].Value.Trim() } else {
            $jsonMatch = [regex]::Match($output,'(?s)(\{\s*"event_category".*?\})\s*\[ Prompt:')
            $modelText = if ($jsonMatch.Success) { $jsonMatch.Groups[1].Value.Trim() } else { "" }
        }
        $candidateMatch = [regex]::Match($modelText,'(?s)^\s*(\{.*\})\s*$')
        $candidate = if ($candidateMatch.Success) { $candidateMatch.Groups[1].Value.Trim() } else { "" }
        $jsonOk = $false; $schemaOk = $false; $semanticOk = $false; $classificationOk = $false; $impactOk = $false; $rawJsonOnly = $false; $failed = @(); $failedClassification = @(); $failedImpact = @()
        if ($candidate) {
            try {
                $actual = ConvertFrom-Json -InputObject $candidate -ErrorAction Stop
                $jsonOk = ($null -ne $actual -and $actual -isnot [array])
                if ($jsonOk) {
                    $keys = @($actual.PSObject.Properties.Name)
                    $schemaOk = (@($required | Where-Object { $_ -notin $keys }).Count -eq 0 -and @($keys | Where-Object { $_ -notin $required }).Count -eq 0)
                    foreach ($k in @("event_category","directional_bias","evidence_status","confidence")) { if ($actual.$k -isnot [string]) { $schemaOk = $false } }
                    if ($actual.affected_assets -isnot [array] -or $actual.mentions_unprovided_numbers -isnot [bool]) { $schemaOk = $false }
                    $rawJsonOnly = ($modelText -ceq $candidate)
                    foreach ($k in $required) {
                        $a = if ($k -eq "affected_assets") { @($actual.$k) -join "|" } else { [string]$actual.$k }
                        $e = if ($k -eq "affected_assets") { @($case.expected.$k) -join "|" } else { [string]$case.expected.$k }
                        if ($a -cne $e) {
                            $failed += $k
                            if ($k -eq "directional_bias") { $failedImpact += $k } else { $failedClassification += $k }
                        }
                    }
                    $classificationOk = ($failedClassification.Count -eq 0)
                    $impactOk = ($failedImpact.Count -eq 0)
                    $semanticOk = ($classificationOk -and $impactOk)
                }
            } catch { $jsonOk = $false }
        }
        $perf = [regex]::Match($output,"Prompt:\s*([0-9.]+)\s*t/s\s*\|\s*Generation:\s*([0-9.]+)\s*t/s")
        $promptTps = $null; $generationTps = $null
        if ($perf.Success) { $promptTps = [double]::Parse($perf.Groups[1].Value,[Globalization.CultureInfo]::InvariantCulture); $generationTps = [double]::Parse($perf.Groups[2].Value,[Globalization.CultureInfo]::InvariantCulture) }
        $fullPass = ($exitCode -eq 0 -and $jsonOk -and $schemaOk -and $semanticOk -and $rawJsonOnly)
        $results.Add([pscustomobject]@{case_id=$case.id;run=$run;exit_code=$exitCode;json_valid=$jsonOk;schema_valid=$schemaOk;classification_match=$classificationOk;market_impact_match=$impactOk;semantic_match=$semanticOk;raw_json_only=$rawJsonOnly;full_pass=$fullPass;failed_fields=($failed -join ";");failed_classification_fields=($failedClassification -join ";");failed_impact_fields=($failedImpact -join ";");prompt_tps=$promptTps;generation_tps=$generationTps;wall_seconds=[math]::Round($sw.Elapsed.TotalSeconds,3);log=$log})
        Write-Host ("{0} #{1}: JSON={2}; schema={3}; semantic={4}; raw_json={5}; generation={6} tok/s" -f $case.id,$run,$jsonOk,$schemaOk,$semanticOk,$rawJsonOnly,$generationTps)
    }
}
$csv = Join-Path $OutputDir ("news_benchmark_" + $stamp + ".csv")
$results | Export-Csv -LiteralPath $csv -NoTypeInformation -Encoding UTF8
$passed = @($results | Where-Object full_pass).Count
Write-Host "`nRuns: $($results.Count); full passes: $passed/$($results.Count)"
foreach ($field in @("json_valid","schema_valid","classification_match","market_impact_match","semantic_match","raw_json_only")) { Write-Host ("{0}: {1}/{2}" -f $field,@($results | Where-Object { $_.$field }).Count,$results.Count) }
Write-Host "`nClassification failures by field:"
foreach ($field in @("event_category","affected_assets","evidence_status","confidence","mentions_unprovided_numbers")) { $count = @($results | Where-Object { $_.failed_classification_fields -split ";" -contains $field }).Count; Write-Host ("{0}: {1}" -f $field,$count) }
Write-Host "Market-impact failures by field:"
Write-Host ("directional_bias: {0}" -f @($results | Where-Object { $_.failed_impact_fields -eq "directional_bias" }).Count)
$measured = @($results | Where-Object { $null -ne $_.generation_tps })
if ($measured.Count) { Write-Host ("Mean prompt: {0:N2} tok/s; mean generation: {1:N2} tok/s" -f (($measured | Measure-Object prompt_tps -Average).Average),(($measured | Measure-Object generation_tps -Average).Average)) }
Write-Host "CSV: $csv"
if ($passed -ne $results.Count) { exit 2 }
