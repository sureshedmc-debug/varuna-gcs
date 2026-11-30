# Shuts the laptop down once merge_all.py (and every train.py) has finished.
# Gives a 10-minute warning; cancel with:  shutdown /a
$log = "C:\Users\Dell\Downloads\varuna-gcs\captain-rl\shutdown_when_done.log"
$deadline = (Get-Date).Date.AddDays(1).AddHours(15.5)      # safety: 15:30 at the latest
if ((Get-Date).Hour -lt 12) { $deadline = (Get-Date).Date.AddHours(15.5) }
"$(Get-Date -f 'HH:mm:ss') watching; deadline $deadline" | Out-File $log -Append -Encoding utf8
while ($true) {
    $busy = Get-CimInstance Win32_Process -Filter "Name like 'py%.exe'" |
            Where-Object { $_.CommandLine -match 'merge_all\.py|train\.py|distill\.py|export\.py' }
    if (-not $busy) { "$(Get-Date -f 'HH:mm:ss') all training finished" | Out-File $log -Append -Encoding utf8; break }
    if ((Get-Date) -gt $deadline) { "$(Get-Date -f 'HH:mm:ss') deadline reached, still running: $($busy.Count)" | Out-File $log -Append -Encoding utf8; break }
    Start-Sleep -Seconds 120
}
$out = "C:\Users\Dell\Downloads\varuna-gcs\boat-hub\rl\captain_twin.json"
if (Test-Path $out) { "merged captain: $out  $((Get-Item $out).LastWriteTime)" | Out-File $log -Append -Encoding utf8 }
else { "merged captain NOT found - check tab c4" | Out-File $log -Append -Encoding utf8 }
"$(Get-Date -f 'HH:mm:ss') shutting down in 10 minutes" | Out-File $log -Append -Encoding utf8
shutdown /s /t 600 /c "VARUNA training finished - shutting down in 10 minutes (cancel: shutdown /a)"

