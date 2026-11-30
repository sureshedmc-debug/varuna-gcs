"""
VARUNA boat - Pixhawk settings for the Pixhawk boat (2026-12-02).

    py pixhawk_setup.py                show what would change (writes nothing)
    py pixhawk_setup.py --apply        back up ALL parameters, write the boat settings,
                                       read them back, restart the Pixhawk, report pre-arm
    py pixhawk_setup.py --apply --wait 120
                                       same, but first wait up to 120 min for the Pixhawk
                                       to be plugged into this laptop's USB
    py pixhawk_setup.py --mav tcp:varuna-boat:5760 --apply
                                       the same through the boat phone (Boat Link 4)

SETUP_PIXHAWK.bat (next to this file's folder) runs: --apply --wait 120.

What the boat looks like to the Pixhawk (ArduRover, FRAME_CLASS 2 = boat):
    RC IN      FS-iA6B receiver, PPM. CH1 steering, CH3 throttle, CH5 scoop knob, CH6 switch
    TWIN THRUSTERS, NO RUDDER (2026-12-10): the Pixhawk mixes the sticks into two motors (skid
    steering): left = throttle + steering, right = throttle - steering. Steer full with no
    throttle = one motor only = turn on the spot.
    MAIN OUT 1 LEFT ESC, forward only            (SERVO1_FUNCTION 73 ThrottleLeft,  rest = MIN)
    MAIN OUT 3 RIGHT ESC, forward only           (SERVO3_FUNCTION 74 ThrottleRight, rest = MIN)
      Forward-only (unidirectional) ESCs: ArduPilot expects reversible ESCs for skid steering;
      TRIM = MIN makes "0" = stopped and anything asking for reverse = stopped (the community
      way to use forward-only ESCs). The boat can't back off a wall: the hub's wall guard
      (captain_guard.py) knows that.
    MAIN OUT 4 scoop servo = the CH5 knob, smoothed (SERVO4_FUNCTION 94 = pixhawk/scoop.lua on the SD card;
                                                  55 RCIN5 passthrough if the script can't be installed)
    AUX OUT 1  brushes relay  (SERVO9_FUNCTION -1 GPIO, RELAY1 pin 50, NOT inverted: pin HIGH = ON)
    USB        the boat phone: GPS_INPUT (GPS1_TYPE 14) + MAVLink to the laptop
    CH6 UP   = MANUAL: you drive with the sticks (MODE1)
    CH6 DOWN = HOLD, and the laptop / missions may drive (MODE2..6)
    Arm: CH6 UP, throttle down, fin stick full right 2 s (ARMING_RUDDER 2). The app never arms.

Safe by design: nothing is written while the boat is armed, a full backup is saved
first (boat-hub/pixhawk/backup_*.param, load it in Mission Planner to undo), every
value is read back, a setting this firmware does not have is reported and skipped,
and your own tuning (cruise speed / throttle, servo ranges, calibrations, MOT_THR_MAX)
is left alone. Calibrations are NOT touched.
"""

import argparse
import json
import math
import os
import sys
import time

from pymavlink import mavutil

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "pixhawk")
HUB_CONFIG = os.path.join(HERE, "hub_config.json")
mavlink = mavutil.mavlink

# Relay board polarity. False = the relay switches ON when AUX OUT 1 is HIGH (RELAY1_INVERTED 0).
# Set True for a board that switches ON at LOW (RELAY1_INVERTED 1).
RELAY_ACTIVE_LOW = False

# (names - the first one this firmware has is used, value, why). Written in this order.
FIXED = [
    (("FRAME_CLASS",), 2, "boat (ArduRover boat mode)"),
    # outputs
    (("SERVO1_FUNCTION",), 73, "MAIN OUT 1 = LEFT motor ESC (ThrottleLeft, skid steering)"),
    (("SERVO3_FUNCTION",), 74, "MAIN OUT 3 = RIGHT motor ESC (ThrottleRight, skid steering)"),
    (("MOT_SLEWRATE",), 0, "throttle follows the stick at once (no ramp delay)"),
    (("SERVO9_FUNCTION",), -1, "AUX OUT 1 = GPIO, for the relay"),
    (("RELAY1_FUNCTION",), 1, "relay 1 is a plain relay"),
    (("RELAY1_PIN", "RELAY_PIN"), 50, "relay 1 on AUX OUT 1 (GPIO 50)"),
    (("BRD_SAFETY_DEFLT", "BRD_SAFETYENABLE"), 0, "no safety switch needed"),
    # receiver and modes
    (("RCMAP_ROLL",), 1, "fins on CH1"),
    (("RCMAP_YAW",), 4, "(unused on the boat; keeps CH1 only for steering)"),
    (("RCMAP_THROTTLE",), 3, "throttle on CH3"),
    (("MODE_CH",), 6, "CH6 switch = mode switch"),
    (("MODE1",), 0, "CH6 UP = MANUAL: you drive"),
    (("MODE2",), 4, "CH6 middle/down = HOLD (the laptop / missions take it from there)"),
    (("MODE3",), 4, "HOLD"),
    (("MODE4",), 4, "HOLD"),
    (("MODE5",), 4, "HOLD"),
    (("MODE6",), 4, "CH6 DOWN = HOLD (the laptop / missions take it from there)"),
    (("RC5_OPTION",), 0, "CH5 knob has no autopilot function (it moves the scoop)"),
    (("RC6_OPTION",), 0, "CH6 is the mode switch only"),
    (("RC8_OPTION",), 0, "CH8 no function (was the old mode switch)"),
    (("RC_OVERRIDE_TIME",), 1, "a laptop stick command lasts 1 s at most, then the receiver has it back"),
    (("SYSID_MYGCS",), 255, "the laptop's id (its stick commands are only taken from 255)"),
    (("ARMING_RUDDER",), 2, "arm / disarm with the fin stick (CH6 UP, throttle down)"),
    (("INITIAL_MODE",), 0, "starts in MANUAL"),
    # GPS from the phone
    (("GPS1_TYPE", "GPS_TYPE"), 14, "GPS = the phone (MAVLink GPS_INPUT over USB)"),
    (("GPS2_TYPE",), 0, "no second GPS"),
    (("EK3_SRC1_POSXY",), 3, "position from GPS"),
    (("EK3_SRC1_VELXY",), 3, "speed from GPS"),
    (("EK3_SRC1_POSZ",), 1, "height from the barometer"),
    (("EK3_SRC1_VELZ",), 0, "no vertical speed (the phone does not give it)"),
    (("EK3_GPS_CHECK",), 0, "phone GPS would fail the strict GPS pre-arm checks"),
    # autonomy
    (("MIS_DONE_BEHAVE",), 0, "mission finished -> HOLD"),
    (("WP_PIVOT_ANGLE", "PIVOT_TURN_ANGLE"), 0, "a boat can't turn on the spot: no pivot turns"),
    (("FENCE_ENABLE",), 0, "no fence (it blocks arming without a GPS fix, e.g. in the pool)"),
    # failsafes
    (("FS_THR_ENABLE",), 2, "radio lost -> HOLD, but a GPS mission in AUTO carries on"),
    (("FS_ACTION",), 2, "failsafe = HOLD"),
    (("FS_GCS_ENABLE",), 0, "laptop link lost: GPS missions carry on (the phone HOLDs GUIDED)"),
    (("FS_CRASH_CHECK",), 0, "no crash check (it trips on a slow boat)"),
    (("FS_EKF_ACTION",), 1, "position lost -> HOLD"),
    # USB = the phone, and through it the laptop
    (("SERIAL0_PROTOCOL",), 2, "USB = MAVLink 2"),
    (("MAV1_RC_CHAN", "SR0_RC_CHAN"), 10, "receiver channels 10 Hz (the phone and hub watch CH6)"),
    (("MAV1_POSITION", "SR0_POSITION"), 5, "position 5 Hz"),
    (("MAV1_EXTRA1", "SR0_EXTRA1"), 20, "attitude 20 Hz (the pool captain steers by the gyro)"),
    (("MAV1_EXTRA2", "SR0_EXTRA2"), 5, "speed / heading 5 Hz"),
    (("MAV1_EXT_STAT", "SR0_EXT_STAT"), 2, "status / GPS 2 Hz"),
    # water quality: the turbidity probe on the ADC 6.6V port, read as "battery 2" (voltage only)
    (("BATT2_MONITOR",), 3, "battery 2 = the turbidity probe's voltage (ADC 6.6V port)"),
]

# The rest of battery 2 only exists once BATT2_MONITOR is on and the Pixhawk restarted:
# written in a second round after that restart (see run()).
TURBIDITY = [
    ("BATT2_VOLT_PIN", 15, "battery 2 reads the ADC 6.6V port (analog pin 15) = the turbidity probe"),
    ("BATT2_VOLT_MULT", 1, "probe volts as they are (no divider)"),
    ("BATT2_CURR_PIN", -1, "no current sensor on battery 2"),
    ("BATT2_LOW_VOLT", 0, "no low-battery failsafe on the probe"),
    ("BATT2_CRT_VOLT", 0, "no critical-battery failsafe on the probe"),
    ("BATT2_FS_LOW_ACT", 0, "no failsafe action on the probe"),
    ("BATT2_FS_CRT_ACT", 0, "no failsafe action on the probe"),
    ("BATT2_ARM_VOLT", 0, "the probe never blocks arming"),
]


SCOOP_LUA = os.path.join(OUT_DIR, "scoop.lua")
SCOOP_REMOTE = "APM/scripts/scoop.lua"


def install_scoop_script(m):
    """Copy pixhawk/scoop.lua to the Pixhawk's SD card (MAVLink FTP) and read it back. True if it is there."""
    try:
        from pymavlink.mavftp import MAVFTP
    except ImportError:
        say("  scoop script: this pymavlink has no FTP - scoop stays a plain CH5 passthrough")
        return False
    try:
        want = open(SCOOP_LUA, "rb").read()
        ftp = MAVFTP(m, m.target_system, m.target_component)
        ftp.cmd_mkdir(["APM/scripts"])
        ftp.process_ftp_reply("CreateDirectory", timeout=5)      # already there = fine
        ftp.cmd_put([SCOOP_LUA, SCOOP_REMOTE])
        r = ftp.process_ftp_reply("CreateFile", timeout=15)
        got = bytearray()
        ftp.cmd_get([SCOOP_REMOTE], callback=lambda fh: got.extend(fh.read()))
        ftp.process_ftp_reply("OpenFileRO", timeout=15)
        if bytes(got) == want:
            say(f"  scoop script: {SCOOP_REMOTE} copied to the SD card and read back OK")
            return True
        say(f"  scoop script: copy failed ({r.error_code if r else '?'}; read back {len(got)} of {len(want)} bytes) - "
            "is there an SD card in the Pixhawk? scoop stays a plain CH5 passthrough")
    except Exception as e:  # noqa: BLE001
        say(f"  scoop script: could not copy it ({e}) - scoop stays a plain CH5 passthrough")
    return False


def turbidity_rows(params):
    """[(name, new, old, why)] for battery 2's pin / scaling that this firmware shows now."""
    return [(n, float(v), params.get(n), why) for n, v, why in TURBIDITY if n in params]


def probe_volts(m, secs=6):
    """The turbidity probe's voltage as the Pixhawk reads it (BATTERY_STATUS id 1), or None."""
    try:
        m.mav.command_long_send(m.target_system, m.target_component, mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                                0, 147, 250000, 0, 0, 0, 0, 0)
    except Exception:  # noqa: BLE001
        pass
    t_end = time.time() + secs
    while time.time() < t_end:
        msg = m.recv_match(type="BATTERY_STATUS", blocking=True, timeout=0.5)
        if msg is not None and int(msg.id) == 1 and msg.voltages and msg.voltages[0] != 65535:
            return msg.voltages[0] / 1000.0
    return None

# Starting values, written ONLY while the parameter still has its factory default
# (so your own tuning is never overwritten).
SOFT = [
    ("CRUISE_SPEED", 2.0, 1.0, "speed held in AUTO (m/s)"),
    ("CRUISE_THROTTLE", 50.0, 35.0, "throttle % for that speed (learn it later)"),
    ("WP_RADIUS", 2.0, 3.0, "phone GPS is good to ~3-5 m"),
    ("ATC_TURN_MAX_G", 0.6, 0.3, "gentle turns"),
]

PIXHAWK_USB_VIDS = (0x1209, 0x26AC, 0x2DAE, 0x3162, 0x0483)


class Tee:
    """Print and keep a copy for the report file."""

    def __init__(self):
        self.lines = []

    def __call__(self, *a):
        s = " ".join(str(x) for x in a)
        print(s, flush=True)
        self.lines.append(s)


say = Tee()


def find_port():
    from serial.tools import list_ports
    for p in list_ports.comports():
        d = (p.description or "") + " " + (p.manufacturer or "")
        if p.vid in PIXHAWK_USB_VIDS or "ArduPilot" in d or "PX4" in d or "Pixhawk" in d or "fmu" in d.lower():
            return p.device
    return None


def connect(address, timeout=15):
    try:
        if address.upper().startswith("COM") or address.startswith("/dev/"):
            # mavserial directly: on Windows mavlink_connection("COM7") can mistake the port for a log file
            m = mavutil.mavserial(address, baud=115200, source_system=255, source_component=190)
        else:
            m = mavutil.mavlink_connection(address, source_system=255, source_component=190)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Cannot open {address}: {e}. Close Mission Planner if it is using the port.")
    t_end = time.time() + timeout
    while time.time() < t_end:
        hb = m.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if hb and hb.type != mavlink.MAV_TYPE_GCS and hb.autopilot == mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA:
            m.target_system, m.target_component = hb.get_srcSystem(), hb.get_srcComponent()
            return m, hb
    m.close()
    raise RuntimeError(f"No Pixhawk heartbeat on {address}. Is Mission Planner using the port?")


def heartbeat(m, timeout=3):
    return m.recv_match(type="HEARTBEAT", blocking=True, timeout=timeout)


def armed(m):
    for _ in range(3):
        hb = heartbeat(m)
        if hb and hb.type != mavlink.MAV_TYPE_GCS:
            return bool(hb.base_mode & mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
    return False


def version(m):
    m.mav.command_long_send(m.target_system, m.target_component, mavlink.MAV_CMD_REQUEST_MESSAGE,
                            0, 148, 0, 0, 0, 0, 0, 0)
    v = m.recv_match(type="AUTOPILOT_VERSION", blocking=True, timeout=3)
    if not v:
        return "?"
    s = v.flight_sw_version
    return f"{s >> 24 & 255}.{s >> 16 & 255}.{s >> 8 & 255}"


def fetch_all(m):
    params, total = {}, None
    m.mav.param_request_list_send(m.target_system, m.target_component)
    last = time.time()
    while time.time() - last < 4:
        p = m.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
        if not p:
            continue
        last = time.time()
        params[p.param_id] = (p.param_value, p.param_index)
        total = p.param_count
        if total and len(params) >= total:
            break
    if total:  # ask again for any that were missed
        have = {i for _, i in params.values()}
        for i in range(total):
            if i not in have:
                for _ in range(2):
                    m.mav.param_request_read_send(m.target_system, m.target_component, b"", i)
                    p = m.recv_match(type="PARAM_VALUE", blocking=True, timeout=1)
                    if p:
                        params[p.param_id] = (p.param_value, p.param_index)
                        break
    return {k: v for k, (v, _) in params.items()}, total


def same(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-5, abs_tol=1e-4)


def set_param(m, name, value):
    for _ in range(3):
        m.mav.param_set_send(m.target_system, m.target_component, name.encode(), float(value),
                             mavlink.MAV_PARAM_TYPE_REAL32)
        t_end = time.time() + 2
        while time.time() < t_end:
            p = m.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
            if p and p.param_id == name:
                if same(p.param_value, value):
                    return True
                break
    return False


def read_param(m, name):
    for _ in range(3):
        m.mav.param_request_read_send(m.target_system, m.target_component, name.encode(), -1)
        t_end = time.time() + 1.5
        while time.time() < t_end:
            p = m.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
            if p and p.param_id == name:
                return p.param_value
    return None


def fmt(v):
    return "-" if v is None else f"{v:g}"


def plan(params, scoop_script=True):
    """[(name, new, old, why)] for everything that has to change, plus notes.
    scoop_script: the smoothing script is on the SD card (else the scoop is a plain CH5 passthrough)."""
    rows, notes = [], []

    def want(name, val, why):
        old = params.get(name)
        rows.append((name, float(val), old, why))

    if scoop_script and "SCR_ENABLE" in params:
        want("SCR_ENABLE", 1, "run the scoop smoothing script (Lua)")
        want("SCR_HEAP_SIZE", 28672, "Lua memory 28 KB: fits scoop.lua (20 KB ran out) and leaves ~23 KB free; 44 KB starves EKF3")
        want("SERVO4_FUNCTION", 94, "MAIN OUT 4 = scoop servo, CH5 knob smoothed by scoop.lua (SCOOP_SPEED %)")
    else:
        want("SERVO4_FUNCTION", 55, "MAIN OUT 4 = scoop servo, straight from the CH5 knob (RCIN5)")
        notes.append("scoop smoothing script not installed (no SD card / scripting) - scoop is a plain CH5 passthrough")

    for names, val, why in FIXED:
        name = next((n for n in names if n in params), None)
        if name is None:
            notes.append(f"{'/'.join(names)} not in this firmware - skipped ({why})")
            continue
        want(name, val, why)

    # Relay polarity (RELAY_ACTIVE_LOW at the top): inverted in the Pixhawk when it can be (4.5+), else in the hub.
    sw_invert = False
    if "RELAY1_INVERTED" in params:
        want("RELAY1_INVERTED", 1 if RELAY_ACTIVE_LOW else 0,
             "relay board switches ON at LOW (active-low)" if RELAY_ACTIVE_LOW else "relay board switches ON at HIGH (not inverted)")
        want("RELAY1_DEFAULT", 0, "brushes OFF at power-up")
    else:
        name = "RELAY1_DEFAULT" if "RELAY1_DEFAULT" in params else "RELAY_DEFAULT"
        if RELAY_ACTIVE_LOW:
            sw_invert = True
            if name in params:
                want(name, 1, "pin HIGH at power-up = active-low relay OFF (this firmware can't invert)")
            notes.append("no RELAY1_INVERTED on this firmware: the boat hub inverts the relay instead")
        elif name in params:
            want(name, 0, "pin LOW at power-up = relay OFF")

    # Turbidity probe: battery 2's pin and scaling (only listed once BATT2_MONITOR is on).
    t_rows = turbidity_rows(params)
    for name, new, _old, why in t_rows:
        want(name, new, why)
    if not t_rows:
        notes.append("battery 2 (turbidity probe) pin / scaling are written after the restart that turns it on")

    # Forward-only ESCs (both): rest at the bottom of their range.
    for n, side in ((1, "left"), (3, "right")):
        if f"SERVO{n}_MIN" in params:
            want(f"SERVO{n}_TRIM", params[f"SERVO{n}_MIN"],
                 f"{side} ESC rests at its minimum = motor stopped (forward only)")
    # Throttle stick: bottom = stop.
    rc3_min = params.get("RC3_MIN")
    if rc3_min is not None:
        want("RC3_TRIM", rc3_min, "throttle stick down = stop (stick does not centre)")
        fs = params.get("FS_THR_VALUE")
        if fs is None or fs >= rc3_min - 20 or fs < 900:
            want("FS_THR_VALUE", max(910, min(975, rc3_min - 50)), "radio failsafe below the lowest stick")

    # Soft starting values.
    for name, factory, val, why in SOFT:
        if name in params and same(params[name], factory):
            want(name, val, why + " (was the factory default)")

    # Compass: use it if it has been calibrated, otherwise leave the compass-less setup alone.
    offs = [params.get(f"COMPASS_OFS_{a}") for a in "XYZ"]
    calibrated = params.get("COMPASS_DEV_ID", 0) and any(o not in (None, 0.0) for o in offs)
    if calibrated:
        want("COMPASS_USE", 1, "compass is calibrated: use it for heading")
        want("EK3_SRC1_YAW", 1, "heading from the compass")
        notes.append("compass is calibrated -> heading from the compass")
    else:
        notes.append("compass NOT calibrated (COMPASS_OFS all 0): left compass-less as it was. "
                     "Calibrate it in Mission Planner for good GPS missions, then run this again.")

    # The "mag field" arming check (compass vs the Earth's field at the GPS spot) blocks
    # arming near the boat's motors / steel (seen: xy diff 141 > 100). Manual driving must work.
    if "ARMING_MAGTHRESH" in params:
        want("ARMING_MAGTHRESH", 0, "no compass-field arming check (motors / steel near the compass fail it)")

    # The user's choice (2026-12-05, "Gyros inconsistent" blocked arming): NO pre-arm checks at all.
    # Arming stays transmitter-only (ARMING_RUDDER 2) and the radio-loss failsafe stays on.
    if "ARMING_SKIPCHK" in params:
        want("ARMING_SKIPCHK", -1, "skip every pre-arm check (your choice: no arming restrictions)")
    elif "ARMING_CHECK" in params:
        want("ARMING_CHECK", 0, "no pre-arm checks (your choice: no arming restrictions)")

    changes = [r for r in rows if r[2] is None or not same(r[2], r[1])]
    return rows, changes, notes, sw_invert


def save_backup(params, stamp):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"backup_{stamp}.param")
    with open(path, "w") as f:
        f.write(f"# VARUNA boat Pixhawk backup {stamp} (load in Mission Planner to undo)\n")
        for k in sorted(params):
            f.write(f"{k},{params[k]:g}\n")
    return path


def set_hub_invert(on):
    try:
        cfg = {}
        if os.path.exists(HUB_CONFIG):
            with open(HUB_CONFIG, encoding="utf-8") as f:
                cfg = json.load(f) or {}
        if bool(cfg.get("relay_sw_invert")) == on:
            return
        cfg["relay_sw_invert"] = on
        tmp = HUB_CONFIG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, HUB_CONFIG)
        say(f"  hub_config.json: relay_sw_invert = {on} (restart Start VARUNA to use it)")
    except Exception as e:  # noqa: BLE001
        say(f"  could not update hub_config.json: {e}")


def reboot(m):
    m.mav.command_long_send(m.target_system, m.target_component,
                            mavlink.MAV_CMD_PREFLIGHT_REBOOT_SHUTDOWN, 0, 1, 0, 0, 0, 0, 0, 0)
    try:
        m.recv_match(type="COMMAND_ACK", blocking=True, timeout=2)
    except Exception:  # noqa: BLE001 - the USB vanished: it is restarting
        pass
    try:
        m.close()
    except Exception:  # noqa: BLE001
        pass


def prearm_report(m, secs=8):
    """Ask the Pixhawk to run its pre-arm checks and collect what it says."""
    m.mav.command_long_send(m.target_system, m.target_component, 401, 0, 0, 0, 0, 0, 0, 0, 0)  # RUN_PREARM_CHECKS
    seen, t_end = [], time.time() + secs
    while time.time() < t_end:
        msg = m.recv_match(type="STATUSTEXT", blocking=True, timeout=0.5)
        if msg and msg.text not in seen:
            seen.append(msg.text)
    return seen


def wait_for_pixhawk(address, minutes):
    """Wait for a Pixhawk to appear (USB plugged in) - returns the address or None."""
    t_end = time.time() + minutes * 60
    told = False
    while time.time() < t_end:
        a = address or find_port()
        if a:
            return a
        if not told:
            say(f"Waiting up to {minutes} min for the Pixhawk on USB (plug it into this laptop)...")
            told = True
        time.sleep(2)
    return None


def run(a):
    address = a.mav or a.port
    if a.wait:
        address = wait_for_pixhawk(address, a.wait)
        if not address:
            say("No Pixhawk was plugged in - nothing done.")
            return 2
        time.sleep(3)  # let it finish booting
    else:
        address = address or find_port()
    if not address:
        say("No Pixhawk on USB. Plug it in (data cable) or use --mav tcp:varuna-boat:5760.")
        return 2

    m, hb = connect(address)
    say(f"Pixhawk on {address}: ArduPilot {version(m)}, vehicle type {hb.type}, system {m.target_system}, "
        f"{'ARMED' if hb.base_mode & 128 else 'disarmed'}")
    if hb.type not in (mavlink.MAV_TYPE_GROUND_ROVER, mavlink.MAV_TYPE_SURFACE_BOAT):
        say("This is not ArduRover firmware (Rover / Boat). Load ArduRover first - nothing written.")
        return 3

    params, total = fetch_all(m)
    say(f"Read {len(params)} of {total} parameters")
    if not params or (total and len(params) < total * 0.95):
        say("Could not read the parameters reliably - nothing written. Try again.")
        return 4
    scoop_ok = True
    if a.apply and not armed(m):
        scoop_ok = install_scoop_script(m)
    rows, changes, notes, sw_invert = plan(params, scoop_ok)
    for name, new, old, why in rows:
        mark = "ok" if old is not None and same(old, new) else "->"
        say(f"  {mark} {name:18} {fmt(old):>8}  wanted {fmt(new):>8}   {why}")
    for n in notes:
        say("  note: " + n)
    if not a.apply:
        say(f"\n{len(changes)} to change. Run with --apply to write them.")
        return 0

    if armed(m):
        say("The boat is ARMED - nothing written. Disarm (CH6 UP, throttle down, fin stick full left 2 s).")
        return 5
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    say(f"\nBackup of all {len(params)} parameters: {save_backup(params, stamp)}")
    bad = []
    for name, new, old, _why in changes:
        if armed(m):
            say("Armed while writing - stopped.")
            return 5
        ok = set_param(m, name, new)
        say(f"  {'set ' if ok else 'FAIL'} {name} {fmt(old)} -> {fmt(new)}")
        if not ok:
            bad.append(name)
    set_hub_invert(sw_invert)
    if bad:
        say(f"\nNOT written: {', '.join(bad)}. Run SETUP_PIXHAWK again; if it keeps failing, set them in Mission Planner.")
    else:
        say(f"\nAll {len(changes)} changes written and read back." if changes else "\nNothing needed changing.")

    if a.no_reboot or not changes:
        if changes:
            say("Restart the Pixhawk (unplug / plug its power) so FRAME_CLASS, GPS and outputs take effect.")
        verify_m = m
    else:
        say("Restarting the Pixhawk so the new settings take effect...")
        reboot(m)
        time.sleep(6)
        verify_m = None
        t_end = time.time() + 60
        while time.time() < t_end and verify_m is None:
            try:
                addr = a.mav or a.port or find_port()
                if addr:
                    verify_m, _ = connect(addr, timeout=8)
            except RuntimeError:
                time.sleep(2)
        if verify_m is None:
            say("The Pixhawk did not come back on USB within 60 s - check it, then run this again to verify.")
            return 6
        say("Pixhawk is back.")
        wrong = []
        for name, new, _old, _why in changes:
            v = read_param(verify_m, name)
            if v is None or not same(v, new):
                wrong.append(f"{name}={fmt(v)}")
        say("All settings still in place after the restart." if not wrong
            else "After restart these differ: " + ", ".join(wrong))

        # Second round: battery 2's pin / scaling only appear after the restart that turned it on.
        if not turbidity_rows(params):
            p2 = {}
            for n, _v, _w in TURBIDITY:
                v = read_param(verify_m, n)
                if v is not None:
                    p2[n] = v
            rows2 = [r for r in turbidity_rows(p2) if r[2] is None or not same(r[2], r[1])]
            if rows2:
                say("\nTurbidity probe (battery 2), second round:")
                for name, new, old, _why in rows2:
                    ok = set_param(verify_m, name, new)
                    say(f"  {'set ' if ok else 'FAIL'} {name} {fmt(old)} -> {fmt(new)}")
                    if not ok:
                        bad.append(name)
                say("Restarting the Pixhawk again so the probe input takes effect...")
                reboot(verify_m)
                time.sleep(6)
                verify_m = None
                t_end = time.time() + 60
                while time.time() < t_end and verify_m is None:
                    try:
                        addr = a.mav or a.port or find_port()
                        if addr:
                            verify_m, _ = connect(addr, timeout=8)
                    except RuntimeError:
                        time.sleep(2)
                if verify_m is None:
                    say("The Pixhawk did not come back on USB within 60 s - check it, then run this again to verify.")
                    return 6
                say("Pixhawk is back.")
            elif not p2:
                say("Battery 2 settings did not appear after the restart: run SETUP_PIXHAWK again for the turbidity probe.")

    pv = probe_volts(verify_m)
    if pv is None:
        say("\nTurbidity probe: no reading yet (run SETUP_PIXHAWK again after a restart if this stays).")
    elif pv < 0.2:
        say(f"\nTurbidity probe: {pv:.2f} V = not plugged in (ADC 6.6V port: 5V, signal, GND; probe switch on A).")
    else:
        say(f"\nTurbidity probe: {pv:.2f} V (clear water reads about 4 V; lower = cloudier).")
    msgs = prearm_report(verify_m)
    pre = [t for t in msgs if "arm" in t.lower() or "gps" in t.lower() or "ekf" in t.lower() or "compass" in t.lower()]
    if pre:
        say("\nWhat the Pixhawk says (pre-arm):")
        for t in pre:
            say("   " + t)
        say("('GPS' messages are normal with the phone unplugged; they go once the phone is on USB with a fix.)")
    else:
        say("\nNo pre-arm complaints.")
    say("\nDone. Next: plug the boat phone into the Pixhawk (OTG), open VARUNA Boat Link, then Start VARUNA.")
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="COM port (found by itself)")
    ap.add_argument("--mav", help="MAVLink address instead of USB, e.g. tcp:varuna-boat:5760 (through the phone)")
    ap.add_argument("--apply", action="store_true", help="write the settings (with a backup first)")
    ap.add_argument("--wait", type=float, default=0, help="minutes to wait for the Pixhawk to be plugged in")
    ap.add_argument("--no-reboot", action="store_true", help="don't restart the Pixhawk after writing")
    a = ap.parse_args()
    try:
        code = run(a)
    except RuntimeError as e:
        say(str(e))
        code = 7
    except KeyboardInterrupt:
        say("Cancelled.")
        code = 8
    os.makedirs(OUT_DIR, exist_ok=True)
    report = os.path.join(OUT_DIR, f"setup_report_{time.strftime('%Y-%m-%d_%H%M%S')}.txt")
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(say.lines) + "\n")
    print(f"\nReport saved: {report}")
    return code


if __name__ == "__main__":
    sys.exit(main())
