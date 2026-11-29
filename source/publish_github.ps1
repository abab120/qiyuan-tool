$ErrorActionPreference = 'Stop'

# 把 source\ 下的源码、runtime 资源、assets 与 README 通过 GitHub Contents API 同步到仓库，
# 再确保 v1.3.2 的 Release 存在并替换其中的 exe / zip 附件。
# 需要环境变量 GITHUB_TOKEN（HKCU\Environment 里已持久化）。

$owner = 'abab120'
$repo = 'qiyuan-tool'
$branch = 'main'
$version = '1.3.2'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path          # ...\source
$repoRoot = Split-Path -Parent $root                             # 仓库根
$token = $env:GITHUB_TOKEN
if ([string]::IsNullOrWhiteSpace($token)) {
    throw 'GITHUB_TOKEN is not set in this PowerShell window.'
}

$headers = @{
    Authorization = "Bearer $token"
    Accept = 'application/vnd.github+json'
    'X-GitHub-Api-Version' = '2022-11-28'
}
$api = "https://api.github.com/repos/$owner/$repo"

function Invoke-GitHubJson {
    param([string]$Method, [string]$Uri, $Body)
    $json = if ($null -ne $Body) { $Body | ConvertTo-Json -Depth 10 -Compress } else { $null }
    $params = @{ Method = $Method; Uri = $Uri; Headers = $headers }
    if ($null -ne $json) { $params.Body = $json; $params.ContentType = 'application/json' }
    Invoke-RestMethod @params
}

function Publish-File([string]$Local, [string]$Remote) {
    if (-not (Test-Path -LiteralPath $Local -PathType Leaf)) { Write-Host "skip (missing) $Remote"; return }
    $sha = $null
    try { $old = Invoke-GitHubJson GET "$api/contents/$Remote`?ref=$branch" $null; $sha = $old.sha } catch { }
    $body = @{
        message = "Update $Remote"
        content = [Convert]::ToBase64String([IO.File]::ReadAllBytes($Local))
        branch  = $branch
    }
    if ($sha) { $body.sha = $sha }
    Invoke-GitHubJson PUT "$api/contents/$Remote" $body | Out-Null
    Write-Host "Uploaded $Remote"
}

Publish-File (Join-Path $repoRoot 'README.md')  'README.md'
Publish-File (Join-Path $repoRoot 'index.html') 'index.html'
Publish-File (Join-Path $repoRoot 'toolbox.png') 'toolbox.png'
Publish-File (Join-Path $root 'README.md')    'source/README.md'
Publish-File (Join-Path $root 'main.py')      'source/main.py'
Publish-File (Join-Path $root 'tool.py')      'source/tool.py'
Publish-File (Join-Path $root 'launcher.py')  'source/launcher.py'
Publish-File (Join-Path $root 'jy_panel.py')  'source/jy_panel.py'
Publish-File (Join-Path $root 'styles_gen.py') 'source/styles_gen.py'
Publish-File (Join-Path $root 'jihao_panel.py') 'source/jihao_panel.py'
Publish-File (Join-Path $root 'updater.py')   'source/updater.py'
Publish-File (Join-Path $root 'reaction_test.py') 'source/reaction_test.py'
Publish-File (Join-Path $root 'Toolbox.spec') 'source/Toolbox.spec'
Publish-File (Join-Path $root 'ToolboxOneDir.spec') 'source/ToolboxOneDir.spec'
Publish-File (Join-Path $root 'publish_github.ps1') 'source/publish_github.ps1'
Publish-File (Join-Path $root 'build.bat')    'source/build.bat'
Publish-File (Join-Path $root 'assets\JiYuTrainer.exe') 'source/assets/JiYuTrainer.exe'
Publish-File (Join-Path $root 'assets\favicon.ico')     'source/assets/favicon.ico'
Publish-File (Join-Path $root 'stub\tool.raw') 'source/stub/tool.raw'
foreach ($name in @('ai_panel.raw', 'reaction_test.raw', 'mythware_panel.raw', 'launcher.raw',
                    'legacy_main.pyc', 'updater.pyc', 'jihao_panel.pyc')) {
    Publish-File (Join-Path $root "runtime\$name") "source/runtime/$name"
}

# 构建产物：dist 里的 slim EXE 复制一份再上传，避免正在运行的 exe 锁文件。
$exeSource = Join-Path $repoRoot "dist\柒悁工具箱.exe"
if (-not (Test-Path -LiteralPath $exeSource)) { throw "Missing build output: $exeSource" }
$uploadTemp = Join-Path ([IO.Path]::GetTempPath()) ("qj-publish-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $uploadTemp -Force | Out-Null
$exeAsset = Join-Path $uploadTemp "Toolbox-v$version.exe"
Copy-Item -LiteralPath $exeSource -Destination $exeAsset -Force

$zipAsset = Join-Path $uploadTemp "Toolbox-v$version.zip"
$stageTool = Join-Path $uploadTemp 'toolbox'
New-Item -ItemType Directory -Path $stageTool -Force | Out-Null
Copy-Item -LiteralPath $exeAsset -Destination (Join-Path $stageTool 'Toolbox.exe') -Force
Compress-Archive -Path $stageTool -DestinationPath $zipAsset -Force
if ((Get-Item -LiteralPath $zipAsset).Length -ge 100000000) {
    throw "ZIP is not below 100 MB: $((Get-Item -LiteralPath $zipAsset).Length) bytes"
}

try { $release = Invoke-GitHubJson GET "$api/releases/tags/v$version" $null }
catch {
    $release = Invoke-GitHubJson POST "$api/releases" @{
        tag_name = "v$version"; target_commitish = $branch
        name = "Qiyuan Toolbox v$version"; body = 'Windows 64-bit toolbox release.'
        draft = $false; prerelease = $false
    }
}
$digest = (Get-FileHash -LiteralPath $exeAsset -Algorithm SHA256).Hash.ToLower()
Invoke-GitHubJson PATCH "$api/releases/$($release.id)" @{
    tag_name = "v$version"; name = "Qiyuan Toolbox v$version"
    body = "Windows 64-bit toolbox release.`nsha256: $digest"
} | Out-Null

$uploadBase = "https://uploads.github.com/repos/$owner/$repo/releases/$($release.id)/assets"
foreach ($assetPath in @($exeAsset, $zipAsset)) {
    $assetName = [IO.Path]::GetFileName($assetPath)
    $old = $release.assets | Where-Object { $_.name -eq $assetName }
    if ($old) { Invoke-RestMethod -Method Delete -Uri $old.url -Headers $headers | Out-Null }
    $uploadUri = "${uploadBase}?name=$([System.Uri]::EscapeDataString($assetName))"
    Invoke-RestMethod -Method Post -Uri $uploadUri -Headers $headers -InFile $assetPath -ContentType 'application/octet-stream' -TimeoutSec 900 | Out-Null
    Write-Host "Uploaded asset $assetName"
}

Remove-Item -LiteralPath $uploadTemp -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Published https://github.com/$owner/$repo/releases/tag/v$version"
