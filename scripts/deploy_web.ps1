# Upload the static web app to Amplify Hosting (manual deployment, no Git needed).
# Usage: .\scripts\deploy_web.ps1 [-Profile bharathG]
param([string]$Profile = "bharathG", [string]$Region = "us-east-1")
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$outputs = (Get-Content (Join-Path $root "cdk-outputs.json") -Raw | ConvertFrom-Json).PalaAlert
$appId = $outputs.AmplifyAppId
$apiUrl = $outputs.ApiUrl.TrimEnd("/")
if (-not $appId -or -not $apiUrl) { throw "cdk-outputs.json is missing AmplifyAppId or ApiUrl. Run cdk deploy first." }

# Amazon Location map key (restricted to this site's domain, so it's safe in the browser).
$mapKey = ""
if ($outputs.MapsKeyName) {
  $mapKey = aws location describe-key --key-name $outputs.MapsKeyName --profile $Profile --region $Region --query "Key" --output text
}

# Stage a copy of web/ with the deployed values in config.js.
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ("pala-web-" + [guid]::NewGuid().ToString("N"))
Copy-Item (Join-Path $root "web") $stage -Recurse
$config = [ordered]@{
  api = $apiUrl
  region = $Region
  mapKey = $mapKey
  cognitoDomain = "$($outputs.CognitoDomain)".TrimEnd("/")
  clientId = "$($outputs.UserPoolClientId)"
  calls = [bool]$outputs.ConnectInstanceId
} | ConvertTo-Json -Compress
Set-Content -Path (Join-Path $stage "config.js") -Value "window.PALA_CONFIG = $config;" -Encoding utf8
$zip = "$stage.zip"
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip -Force

$deployment = aws amplify create-deployment --app-id $appId --branch-name main --profile $Profile --region $Region --output json | ConvertFrom-Json
Invoke-WebRequest -Uri $deployment.zipUploadUrl -Method Put -InFile $zip -ContentType "application/zip" -UseBasicParsing | Out-Null
aws amplify start-deployment --app-id $appId --branch-name main --job-id $deployment.jobId --profile $Profile --region $Region --output json | Out-Null

for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Seconds 5
  $status = aws amplify get-job --app-id $appId --branch-name main --job-id $deployment.jobId --profile $Profile --region $Region --query "job.summary.status" --output text
  if ($status -in @("SUCCEED", "FAILED", "CANCELLED")) { break }
}
Remove-Item $stage -Recurse -Force
Remove-Item $zip -Force
Write-Output "Amplify deployment $($deployment.jobId): $status"
Write-Output "App: $($outputs.AppUrl)"
if ($status -ne "SUCCEED") { exit 1 }
