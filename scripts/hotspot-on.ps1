# Turn on the Windows Mobile hotspot (the boat ESP32 joins it). Used by START_VARUNA.bat.
#   hotspot-on.ps1          turn it on if it is off
#   hotspot-on.ps1 -Check   only say whether it is on (changes nothing)
# Set the hotspot's name, password and band (2.4 GHz!) once in Windows Settings >
# Network & internet > Mobile hotspot. Windows only allows it while this laptop has internet.
param([switch]$Check)
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
      $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
      $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  function Await($op, $type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
  }
  $conn = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]::GetInternetConnectionProfile()
  if (-not $conn) { Write-Host '[hotspot] no internet on this laptop - Windows will not start the hotspot. Connect to Wi-Fi first.'; exit 1 }
  $tm = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]::CreateFromConnectionProfile($conn)
  $cfg = $tm.GetCurrentAccessPointConfiguration()
  $on = $tm.TetheringOperationalState -eq 1
  if ($on) { Write-Host "[hotspot] already ON: $($cfg.Ssid)"; exit 0 }
  if ($Check) { Write-Host "[hotspot] OFF (name: $($cfg.Ssid))"; exit 0 }
  $r = Await ($tm.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
  if ($r.Status -eq 0) { Write-Host "[hotspot] turned ON: $($cfg.Ssid)"; exit 0 }
  Write-Host "[hotspot] could not turn it on ($($r.Status)) - turn on Mobile hotspot in Windows Settings."
  exit 1
} catch {
  Write-Host "[hotspot] could not check it ($($_.Exception.Message)) - turn on Mobile hotspot in Windows Settings."
  exit 1
}
