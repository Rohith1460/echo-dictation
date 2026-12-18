# Echo installer: dependencies, models, and a Desktop shortcut. Run: powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pip install -r requirements.txt
python scripts/fetch_one.py Systran/faster-whisper-base.en models/whisper-base.en
if (-not (Test-Path models/audio/separator.onnx)) {
    Write-Host "Optional, to separate overlapping voices:  pip install torch torchaudio onnx ; python scripts/export_separator.py"
}
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Echo.lnk")
$lnk.TargetPath = (Get-Command pythonw).Source
$lnk.Arguments = "`"$PSScriptRoot\app\main.py`""
$lnk.WorkingDirectory = $PSScriptRoot
$lnk.Save()
Write-Host "Echo is ready. Double-click the Echo shortcut on your Desktop."
