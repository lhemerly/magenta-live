$ErrorActionPreference='Stop'
cargo build --manifest-path shell/Cargo.toml --locked --release
if ($LASTEXITCODE) { throw 'Rust build failed' }
mkdir dist
Copy-Item shell/target/release/magenta-live.exe 'dist/Magenta Live.exe'
Copy-Item runtime/audiocpp_cli.exe,runtime/budget.exe,runtime/ENGINE-NOTICES.txt,packaging/Get-model.cmd,models.json,README.md dist/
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
Set-Location $env:GITHUB_WORKSPACE
$p=Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT /NORESTART' -Wait -PassThru
if ($p.ExitCode -ne 0 -or (Test-Path "$app\Magenta Live.exe")) {throw 'Uninstall failed'}
Write-Host 'Install, interactive window IPC, selector and uninstall succeeded'
