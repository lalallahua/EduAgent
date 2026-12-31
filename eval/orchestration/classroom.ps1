param(
  [Parameter(Mandatory)][string]$Version,
  [Parameter(Mandatory)][pscredential]$Credential,
  [string]$BaseUrl="http://127.0.0.1:3000/api/eduagent"
)
$ErrorActionPreference='Stop'
$login=@{email=$Credential.UserName;password=$Credential.GetNetworkCredential().Password}
Invoke-RestMethod -Uri "$BaseUrl/account/login" -Method Post -Body ($login|ConvertTo-Json) -ContentType "application/json" -SessionVariable web | Out-Null
try {
  $history=Invoke-RestMethod "$BaseUrl/study/history" -WebSession $web
  $visit=$history.visits|Where-Object version -eq $Version|Select-Object -First 1
  if (!$visit) {throw "Open the MSE lesson on the test account first."}
  $cases=@(
    @("teacher","老师，请用原图 10、20 和重建 12、16 举例计算 MSE。"),
    @("assistant","不直接告诉我结果，能给我一个提示怎么从 MSE 换算到 RMSE 吗？"),
    @("analysis","分析型同学，请比较误差平方 4 和 16 各自贡献多少。"),
    @("challenge","质疑型同学，请给一个误差平均为零却不能说重建完美的反例。"),
    @("assistant","我把 4 加 16 之后直接开方，哪里错了？"),
    @("teacher","为什么开平方以后就可以用原来的灰度单位解释结果？")
  )
  $rows=foreach ($case in $cases) {
    $payload=@{kind="ask";scene_id=$visit.scene;locale="zh-CN";text=$case[1]}
    $res=Invoke-WebRequest "$BaseUrl/classrooms/$($visit.id)/messages" -WebSession $web -Method Post -ContentType "application/json; charset=utf-8" -Body ($payload|ConvertTo-Json)
    $sse=[string]$res.Content
    $head=[regex]::Match($sse,'event: ?turn.started\r?\ndata: ?([^\r\n]+)')
    $trace=($head.Groups[1].Value | ConvertFrom-Json).trace_id
    if (!$trace) {throw "Missing trace, HTTP $($res.StatusCode)"}
    $run=(Invoke-RestMethod "$BaseUrl/study/metrics?trace_id=$trace" -WebSession $web).turns[0]
    Write-Host $case[0] $run.status $run.speaker $run.elapsed
    [ordered]@{question=$case[1];expected=$case[0];actual=$run.speaker;trace=$trace;
      correct=($run.speaker -eq $case[0] -and $run.status -eq 'success');status=$run.status;
      elapsed_ms=$run.elapsed;first_ms=$run.first;tokens=$run.usage.tokens;recall_count=$run.recall_count;
      operations=@($run.calls.operation);steps=$run.steps}
  }
  $rows|ConvertTo-Json -Depth 6|Set-Content -Encoding UTF8 "$PSScriptRoot/classroom_results.json"
}finally{
  Invoke-RestMethod "$BaseUrl/account/logout" -Method Post -WebSession $web|Out-Null
}