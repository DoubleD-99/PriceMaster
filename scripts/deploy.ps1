<#
Локальная часть деплоя на VPS: собрать (по умолчанию), закачать образы
и пересоздать контейнеры api/web без сборки на сервере.

Пример:
  .\scripts\deploy.ps1
  .\scripts\deploy.ps1 -ApiTag v1.0.5 -WebTag v1.0.8 -RemoveOldImages
  .\scripts\deploy.ps1 -SkipBuild
#>
param(
  [string] $SshHost = 'pm-demo',
  [string] $RemoteDir = '/opt/pricemaster',
  [string] $ComposeFile = 'docker-compose.prod.yml',
  [string] $ApiTag = '',
  [string] $WebTag = '',
  [switch] $SkipBuild,
  [switch] $RemoveOldImages
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-Checked {
  param([string] $File, [string[]] $Arguments)
  & $File @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "Команда '$File $($Arguments -join ' ')' завершилась с кодом $LASTEXITCODE"
  }
}

function Get-NextTag {
  param([string] $Current)
  # $Current may be "v1.0.1" or "pricemaster-api:v1.0.1"; return only the version tag.
  if ($Current -match '(^|:)v(?<major>\d+)\.(?<minor>\d+)\.(?<patch>\d+)$') {
    $major = $Matches['major']
    $minor = $Matches['minor']
    $patch = [int] $Matches['patch'] + 1
    return "v${major}.${minor}.${patch}"
  }
  return 'v' + (Get-Date -Format 'yyyyMMddHHmmss')
}

$root = Split-Path -Parent $PSScriptRoot
$remoteScript = Join-Path $PSScriptRoot 'deploy-remote.sh'

if (-not (Test-Path $remoteScript)) {
  throw "Не найден $remoteScript"
}

if (-not $SkipBuild) {
  Push-Location $root
  try {
    Write-Host '==> Сборка образов локально'
    Invoke-Checked 'docker' @('compose', 'build', 'api', 'web')
  } finally {
    Pop-Location
  }
}

if ($ApiTag -eq '' -or $WebTag -eq '') {
  Write-Host '==> Читаю текущие теги на VPS'
  $lines = @(ssh $SshHost "grep -E '^(API_IMAGE|WEB_IMAGE)=' $RemoteDir/.env")
  if ($LASTEXITCODE -ne 0) {
    throw "Не удалось прочитать .env на $SshHost"
  }
  $apiCurrent = (($lines | Where-Object { $_ -like 'API_IMAGE=*' }) -replace '^API_IMAGE=', '')
  $webCurrent = (($lines | Where-Object { $_ -like 'WEB_IMAGE=*' }) -replace '^WEB_IMAGE=', '')
  if ($ApiTag -eq '') { $ApiTag = Get-NextTag -Current $apiCurrent }
  if ($WebTag -eq '') { $WebTag = Get-NextTag -Current $webCurrent }
}

Write-Host "==> Теги: api=$ApiTag web=$WebTag"

Invoke-Checked 'docker' @('tag', 'pricemaster-api:latest', "pricemaster-api:$ApiTag")
Invoke-Checked 'docker' @('tag', 'pricemaster-web:latest', "pricemaster-web:$WebTag")

$archiveName = "pricemaster-$ApiTag-$WebTag.tar".Replace(':', '_')
$archivePath = Join-Path $root $archiveName

try {
  Write-Host '==> Сохранение образов'
  Invoke-Checked 'docker' @('save', '-o', $archivePath, "pricemaster-api:$ApiTag", "pricemaster-web:$WebTag")

  Write-Host '==> Закачка на VPS'
  Invoke-Checked 'scp' @($archivePath, "$($SshHost):/tmp/$archiveName")
  Invoke-Checked 'scp' @($remoteScript, "$($SshHost):/tmp/pricemaster-deploy-remote.sh")

  Write-Host '==> Деплой на VPS'
  $removeFlag = if ($RemoveOldImages) { 'true' } else { 'false' }
  $remoteCmd = "bash /tmp/pricemaster-deploy-remote.sh '$RemoteDir' '$ComposeFile' '$archiveName' '$ApiTag' '$WebTag' '$removeFlag'"
  Invoke-Checked 'ssh' @($SshHost, $remoteCmd)
} finally {
  ssh $SshHost 'rm -f /tmp/pricemaster-deploy-remote.sh' | Out-Null
  if (Test-Path $archivePath) {
    Remove-Item $archivePath -Force
  }
}

Write-Host '==> Готово'
