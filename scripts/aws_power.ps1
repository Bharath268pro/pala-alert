# Turn Pala Alert's AWS spend down (off) or back up (on), see what is running (status), or delete everything (delete).
#
#   .\scripts\aws_power.ps1 status     what is on, and what the last days cost before credits
#   .\scripts\aws_power.ps1 off        pause: remove AWS WAF and the CloudWatch dashboard, disable the 3 schedules
#                                      (evening check, daily statistics, virtual sensor). The website, API, data,
#                                      sign-in and links keep working, so anyone can still open the app.
#   .\scripts\aws_power.ps1 on         everything back exactly as before (a normal deploy)
#   .\scripts\aws_power.ps1 delete     remove the whole stack: data, website and links are gone for good (asks first)
#
# Why through CDK: the stack is managed by CloudFormation. Deleting its resources by hand with the AWS CLI
# would make the next deploy fail, so "off" and "on" redeploy the same stack with -c paused=true / false.
# The alert email is read from the deployed ops SNS subscription, so it never has to be written in this repo.
param(
  [Parameter(Position = 0, Mandatory = $true)][ValidateSet("status", "off", "on", "delete")][string]$Mode,
  [string]$Profile = "bharathG",
  [string]$Region = "us-east-1",
  [string]$AlertEmail = $env:PALA_ALERT_EMAIL,
  [int]$AckTimeoutMinutes = 3
)
$ErrorActionPreference = "Stop"
$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
$root = Split-Path -Parent $PSScriptRoot
$aws = @("--profile", $Profile, "--region", $Region)

function Get-AlertEmail {
  if ($AlertEmail) { return $AlertEmail }
  $topic = aws sns list-topics @aws --query "Topics[?contains(TopicArn, 'OpsAlerts')].TopicArn | [0]" --output text
  if ($topic -and $topic -ne "None") {
    $email = aws sns list-subscriptions-by-topic --topic-arn $topic @aws --query "Subscriptions[?Protocol=='email'].Endpoint | [0]" --output text
    if ($email -and $email -ne "None") { return $email }
  }
  throw "Could not find the alert email. Run again with -AlertEmail you@example.com (or set PALA_ALERT_EMAIL)."
}

function Invoke-Deploy([bool]$paused) {
  $email = Get-AlertEmail
  Push-Location (Join-Path $root "infra")
  # CDK writes notices to stderr; in Windows PowerShell 5.1 that must not count as an error. The exit code decides.
  $ErrorActionPreference = "Continue"
  try {
    npx cdk deploy --profile $Profile --require-approval never `
      -c alertEmail=$email -c ackTimeoutMinutes=$AckTimeoutMinutes -c paused=$($paused.ToString().ToLower()) `
      --outputs-file (Join-Path $root "cdk-outputs.json")
    if ($LASTEXITCODE -ne 0) { throw "cdk deploy failed (exit $LASTEXITCODE)" }
  } finally { Pop-Location; $ErrorActionPreference = "Stop" }
}

function Show-Status {
  Write-Host "`n== Pala Alert on AWS ($Region) ==" -ForegroundColor Cyan
  $stack = aws cloudformation describe-stacks --stack-name PalaAlert @aws --query "Stacks[0].[StackStatus, Outputs[?OutputKey=='Paused'].OutputValue | [0]]" --output text 2>$null
  if (-not $stack) { Write-Host "Stack PalaAlert: not deployed"; return }
  $parts = $stack -split "\s+"
  Write-Host ("Stack:      {0}   paused: {1}" -f $parts[0], ($(if ($parts[1] -eq "true") { "YES (low cost)" } else { "no (fully on)" })))
  $waf = aws wafv2 list-web-acls --scope REGIONAL @aws --query "WebACLs[?Name=='pala-alert-api'].Name | [0]" --output text
  Write-Host ("AWS WAF:    {0}" -f $(if ($waf -and $waf -ne "None") { "ON  (billed hourly, about `$9/month)" } else { "off" }))
  $dash = aws cloudwatch list-dashboards --dashboard-name-prefix PalaAlert @aws --query "DashboardEntries[0].DashboardName" --output text
  Write-Host ("Dashboard:  {0}" -f $(if ($dash -and $dash -ne "None") { "ON  (about `$3/month)" } else { "off" }))
  aws scheduler list-schedules --name-prefix pala-alert @aws --query "Schedules[].[Name, State]" --output text |
    ForEach-Object { $s = $_ -split "\s+"; Write-Host ("Schedule:   {0,-34} {1}" -f $s[0], $s[1]) }
  $start = (Get-Date).AddDays(-3).ToString("yyyy-MM-dd"); $end = (Get-Date).AddDays(1).ToString("yyyy-MM-dd")
  $filter = "Dimensions={Key=RECORD_TYPE,Values=[Usage]}"  # shorthand: PowerShell 5.1 strips quotes from JSON arguments
  Write-Host "Spend before credits (USD), last days:"
  aws ce get-cost-and-usage @aws --time-period Start=$start,End=$end --granularity DAILY --metrics UnblendedCost --filter $filter `
    --query "ResultsByTime[].[TimePeriod.Start, Total.UnblendedCost.Amount]" --output text |
    ForEach-Object { $c = $_ -split "\s+"; Write-Host ("  {0}  {1:N3}" -f $c[0], [double]$c[1]) }
  Write-Host "(Cost Explorer lags by up to a day, and each status call costs `$0.01.)`n"
}

switch ($Mode) {
  "status" { Show-Status }
  "off" {
    Write-Host "Pausing: removing WAF and the dashboard, disabling schedules. The site and API stay up." -ForegroundColor Yellow
    Invoke-Deploy $true
    Show-Status
  }
  "on" {
    Write-Host "Turning everything back on (WAF, dashboard, schedules)." -ForegroundColor Green
    Invoke-Deploy $false
    Show-Status
  }
  "delete" {
    Write-Host "This deletes the WHOLE stack: farmers, alerts, audio, statistics, the website and its links. It cannot be undone." -ForegroundColor Red
    $answer = Read-Host "Type DELETE to continue"
    if ($answer -ne "DELETE") { Write-Host "Cancelled. Nothing was changed."; break }
    Push-Location (Join-Path $root "infra")
    $ErrorActionPreference = "Continue"
    try { npx cdk destroy PalaAlert --profile $Profile --force; if ($LASTEXITCODE -ne 0) { throw "cdk destroy failed" } } finally { Pop-Location }
    Write-Host "Deleted. To rebuild later: .\scripts\aws_power.ps1 on (new links), then .\scripts\deploy_web.ps1"
  }
}
