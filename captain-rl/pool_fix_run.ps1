# 2026-12-11 pool fix: retrain the pool captain with the new rules (no parking the scoop tipped,
# new bottles appear mid-run), then merge it with the river captain again and put it in the hub.
# The captains from before are in backup_20261211_before_poolfix\.
Set-Location $PSScriptRoot
$init = "backup_20261211_before_poolfix\runs_twin_pool\best.pt"
Write-Host "$(Get-Date -Format HH:mm:ss) step 1/2: pool captain, fine-tuned from $init (2.5 h at most)"
py train.py --twin --pool --fresh --init $init --hours 2.5 --patience-hours 1 --eval-every 20 --lr 2e-4
if ($LASTEXITCODE -ne 0) { Write-Host "pool training failed ($LASTEXITCODE): stopping"; exit 1 }
Write-Host "$(Get-Date -Format HH:mm:ss) step 2/2: merge with the river captain (about 3.5 h)"
py merge_all.py --now
Write-Host "$(Get-Date -Format HH:mm:ss) all done (exit $LASTEXITCODE)"
