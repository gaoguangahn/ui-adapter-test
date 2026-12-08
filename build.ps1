$ErrorActionPreference = 'Stop'
$rootPath = $PSScriptRoot
$pythonPath = Join-Path $rootPath '.venv\Scripts\python.exe'
$buildPath = Join-Path $rootPath 'build'
$distPath = Join-Path $rootPath 'dist'
$guidePath = Join-Path $rootPath 'docs\使用说明.html'
if (!(Test-Path -LiteralPath $guidePath -PathType Leaf)) { throw '缺少发布用的使用说明' }

& $pythonPath -m PyInstaller --noconfirm --windowed --onedir --name '适配测试' --icon (Join-Path $rootPath 'app\ui\qml\assets\app.ico') --workpath $buildPath --specpath $buildPath --distpath (Join-Path $buildPath staged) --collect-data uiautomator2 --collect-data adbutils --add-data "$(Join-Path $rootPath 'app\ui\qml');app/ui/qml" (Join-Path $rootPath 'main.py')
if ($LASTEXITCODE -ne 0) { throw '生成 Windows 发布目录失败' }

$release = Join-Path $distPath '适配测试'
[IO.Directory]::CreateDirectory($release) | Out-Null
Copy-Item -Path (Join-Path $buildPath 'staged/适配测试/*') -Destination $release -Recurse -Force
Copy-Item -LiteralPath $guidePath -Destination $release -Force
