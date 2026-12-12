$ErrorActionPreference='Stop'
cargo build --manifest-path shell/Cargo.toml --locked --release
if ($LASTEXITCODE) { throw 'Rust build failed' }
mkdir dist
Copy-Item shell/target/release/magenta-live.exe 'dist/Magenta Live.exe'
Copy-Item runtime/audiocpp_cli.exe,runtime/budget.exe,runtime/ENGINE-NOTICES.txt,packaging/Get-model.cmd,original.py,models.json,README.md dist/
Copy-Item licenses dist/ -Recurse
$compiler="${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $compiler)) {choco install innosetup -y --no-progress}
& $compiler packaging/windows.iss
if ($LASTEXITCODE) { throw 'Installer build failed' }
$app=Join-Path $env:RUNNER_TEMP 'Magenta Smoke'
$p=Start-Process ./Magenta-Live-Windows-x64-Setup.exe -ArgumentList "/VERYSILENT /NORESTART /DIR=`"$app`"" -Wait -PassThru
if ($p.ExitCode -ne 0) {throw 'Install failed'}
Set-Location $app
if (!(Test-Path 'audiocpp_cli.exe') -or !(Test-Path 'budget.exe')) {throw 'Missing engine'}
$p=Start-Process '.\Magenta Live.exe' -ArgumentList '--window-test' -PassThru
if (!$p.WaitForExit(65000)) {$p.Kill();throw 'WebView2 did not report ready'}
if ($p.ExitCode -ne 0 -or !(Test-Path 'window-test.ok')) {throw "Window smoke failed $($p.ExitCode), IPC present $(Test-Path window-ipc.ok)"}
Get-Content window-test.ok
foreach ($name in 'Magenta Live.exe','budget.exe','audiocpp_cli.exe') {
  $bytes=[IO.File]::ReadAllBytes((Join-Path $app $name))
  $offset=[BitConverter]::ToUInt32($bytes,60)
  if ([BitConverter]::ToUInt16($bytes,$offset+4) -ne 0x8664) {throw 'Expected AMD64'}
}
if (!(Test-Path 'original.py')) { throw 'Missing importer' }
if ((Get-PSDrive -Name $app.Substring(0,1)).Free -ge 25000000000) {
  python -I original.py --yes
  if ($LASTEXITCODE) { throw 'Original model import failed' }
} else {
  Write-Host 'Runner disk limited. Checking incomplete source refusal.'
  Set-Content 'models/magenta-rt3-base-q8_0.gguf' 'invalid'
  python -I original.py --yes
  if (!$LASTEXITCODE -or (Test-Path models/magenta-rt3-base-original.gguf)) {throw 'Invalid checkpoint accepted'}
  $global:LASTEXITCODE=0
}
Set-Location $env:GITHUB_WORKSPACE
$p=Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT /NORESTART' -Wait -PassThru
if ($p.ExitCode -ne 0 -or (Test-Path "$app\Magenta Live.exe")) {throw 'Uninstall failed'}
Write-Host 'Install, interactive window IPC, selector and uninstall succeeded'
