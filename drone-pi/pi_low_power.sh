#!/bin/bash
# VARUNA drone Pi (Pi 3B+): draw less power so a weak supply browns out less.
#
#   sudo bash pi_low_power.sh            apply, then reboot
#   sudo bash pi_low_power.sh --undo     put everything back, then reboot
#   bash pi_low_power.sh --status        show what is on/off now (no sudo)
#   bash pi_low_power.sh --dry-run       print what apply would do (no sudo)
#   add --no-reboot to apply/undo to skip the reboot
#
# What it changes (all undone by --undo):
#   config.txt : CPU capped at 1000 MHz (3B+ default 1400), audio off, green ACT LED off.
#                The red PWR LED stays: it blinks when the voltage dips, keep watching it.
#   services   : bluetooth, NFS/rpcbind, udisks2, accounts-daemon, lightdm switched off;
#                the apt/man-db timers too, so no update job eats CPU in flight.
# What it does NOT touch: Wi-Fi (and its power-save stays as it is), Tailscale, SSH,
#   avahi (the laptop finds the Pi by name), the camera, the varuna-drone service, eth0.
#
# Software only lowers the draw. A Pi that shows undervoltage needs a real 5.1 V 2.5-3 A
# supply (UBEC/buck set to 5.2 V) on a short thick cable - see the end of this file's output.
set -u

CFG="${VARUNA_CFG:-/boot/firmware/config.txt}"
[ -f "$CFG" ] || CFG=/boot/config.txt
STATE="${VARUNA_STATE:-/etc/varuna-low-power.units}"
UNITS="bluetooth.service hciuart.service nfs-blkmap.service rpcbind.service rpcbind.socket
nfs-client.target udisks2.service accounts-daemon.service lightdm.service
apt-daily.timer apt-daily-upgrade.timer man-db.timer"
BEGIN="# >>> VARUNA low power >>>"
END="# <<< VARUNA low power <<<"

MODE=apply; REBOOT=1; DRY=0
for a in "$@"; do
  case "$a" in
    --undo) MODE=undo ;;
    --status) MODE=status ;;
    --dry-run) DRY=1; REBOOT=0 ;;
    --no-reboot) REBOOT=0 ;;
    *) echo "unknown option: $a"; exit 2 ;;
  esac
done

run() { if [ "$DRY" = 1 ]; then echo "  would run: $*"; else "$@"; fi; }
runq() { if [ "$DRY" = 1 ]; then echo "  would run: $*"; else "$@" >/dev/null 2>&1; fi; }

status() {
  echo "== VARUNA low power: status =="
  if grep -qF "$BEGIN" "$CFG"; then echo "config.txt : low-power block ON"; else echo "config.txt : low-power block off"; fi
  grep -E '^[[:space:]]*(arm_freq|dtparam=audio)' "$CFG" | sed 's/^/             /'
  for u in $UNITS; do
    st=$(systemctl is-enabled "$u" 2>/dev/null); [ -n "$st" ] || st="not installed"
    printf '  %-26s %s\n' "$u" "$st"
  done
  if command -v vcgencmd >/dev/null; then
    t=$(vcgencmd get_throttled | cut -d= -f2)
    echo "throttled  : $t   (0x0 = never browned out since boot)"
    v=$(( t )); [ $(( v & 0x1 )) -ne 0 ] && echo "             UNDERVOLTAGE RIGHT NOW"
    [ $(( v & 0x10000 )) -ne 0 ] && echo "             undervoltage has happened since boot"
    echo "CPU clock  : $(( $(vcgencmd measure_clock arm | cut -d= -f2) / 1000000 )) MHz, core $(vcgencmd measure_volts core | cut -d= -f2)"
  fi
}

if [ "$MODE" = status ]; then status; exit 0; fi
if [ "$DRY" = 0 ] && [ "$(id -u)" != 0 ]; then echo "Run it with sudo:  sudo bash $0 $*"; exit 1; fi

if [ "$MODE" = apply ]; then
  echo "== VARUNA low power: applying =="
  # 1. config.txt (backup first, once per run)
  if grep -qF "$BEGIN" "$CFG"; then
    echo "config.txt : already has the low-power block"
  else
    run cp -a "$CFG" "$CFG.varuna-bak-$(date +%Y%m%d-%H%M%S)"
    if [ "$DRY" = 1 ]; then
      echo "  would comment out: $(grep -E '^dtparam=audio=on' "$CFG")"
      echo "  would append the block: arm_freq=1000, dtparam=audio=off, ACT LED off"
    else
      sed -i 's/^dtparam=audio=on/#VARUNA# dtparam=audio=on/' "$CFG"
      cat >>"$CFG" <<EOF

$BEGIN
[all]
# CPU capped at 1000 MHz (3B+ default 1400): lower peak current, the drone code fits easily.
arm_freq=1000
# No sound card on a drone.
dtparam=audio=off
# Green ACT LED off. The red PWR LED stays on so it can still show undervoltage.
dtparam=act_led_trigger=none
dtparam=act_led_activelow=off
$END
EOF
      echo "config.txt : CPU 1000 MHz, audio off, ACT LED off (backup next to it)"
    fi
  fi
  # 2. services: remember which ones were on so --undo can bring back exactly those
  on=""
  for u in $UNITS; do
    st=$(systemctl is-enabled "$u" 2>/dev/null)
    case "$st" in enabled|static|indirect) ;; *) continue ;; esac
    [ "$st" = enabled ] && on="$on $u"
    runq systemctl disable --now "$u"
    [ "$DRY" = 1 ] || echo "service    : $u off"
  done
  if [ -n "$on" ]; then
    if [ "$DRY" = 1 ]; then echo "  would remember in $STATE:$on"
    else
      touch "$STATE"
      for u in $on; do grep -qx "$u" "$STATE" || echo "$u" >>"$STATE"; done
    fi
  fi
else
  echo "== VARUNA low power: undoing =="
  if grep -qF "$BEGIN" "$CFG"; then
    run cp -a "$CFG" "$CFG.varuna-bak-$(date +%Y%m%d-%H%M%S)"
    if [ "$DRY" = 0 ]; then
      sed -i "/^$BEGIN\$/,/^$END\$/d" "$CFG"
      sed -i 's/^#VARUNA# //' "$CFG"
    fi
    echo "config.txt : back to normal (1400 MHz, audio on, ACT LED on)"
  else
    echo "config.txt : no low-power block, nothing to undo"
  fi
  if [ -f "$STATE" ]; then
    while read -r u; do
      [ -n "$u" ] || continue
      runq systemctl enable --now "$u"
      echo "service    : $u back on"
    done <"$STATE"
    run rm -f "$STATE"
  fi
fi

echo
echo "Power tips that matter more than any setting:"
echo "  - Feed the Pi 5.1-5.25 V that can give 2.5-3 A (official 5.1 V 2.5 A PSU on the bench;"
echo "    on the drone a 5 V 3 A UBEC/buck set to 5.2 V, not the Pixhawk or a phone charger)."
echo "  - Short thick cable (20 AWG, under 30 cm); thin micro-USB leads drop 0.3-0.5 V by themselves."
echo "  - Or solder the 5 V/GND to GPIO pins 2/6 straight from the buck."
echo "  - Check after reboot:  vcgencmd get_throttled   (0x0 is good)"

if [ "$REBOOT" = 1 ]; then
  echo
  echo "Rebooting in 5 s so config.txt takes effect (Ctrl+C to skip)..."
  sleep 5
  systemctl reboot
fi
