# VARUNA boat — Pixhawk wiring and setup (since 2026-12-02)

The **Pixhawk** (ArduRover) drives the boat; the **boat phone** sits on the Pixhawk's USB and gives
it GPS, video and the link to the laptop. Since 2026-12-03 a small **ESP32** is on the phone too
(through a **USB OTG hub**): it switches the **LED strip + buzzer** relay and reads the **turbidity probe**.

```
FS-i6 ))) FS-iA6B (PPM) ──> Pixhawk RCIN
                            Pixhawk MAIN 1 ──> LEFT motor ESC   (twin thrusters, no rudder)
                            Pixhawk MAIN 3 ──> RIGHT motor ESC
                            Pixhawk MAIN 4 ──> scoop servo
                            Pixhawk AUX 1  ──> relay board IN (brushes)
                            Pixhawk USB ──┐
   ESP32 (sketch varuna_esp32_phone) USB ──┴─ USB OTG hub ──> boat phone (VARUNA Boat Link 4.1)
     D23 -> LED + buzzer relay                     │ phone GPS -> Pixhawk (GPS_INPUT)
     D34 <- turbidity probe (10k/20k divider)      │ ESP32 relay + probe <-> :8080/esp32
                                                   │ camera   -> :8080
                                                   └ Tailscale (varuna-boat) ──> laptop boat hub :8001 ──> VARUNA GCS app
```

## 1. Wiring

| From | To | Notes |
|---|---|---|
| FS-iA6B **PPM** output | Pixhawk **RCIN** | Receiver in PPM mode (FS-i6: System > RX setup > Output mode > PPM). |
| Pixhawk **MAIN OUT 1** | **LEFT** motor ESC signal | Twin thrusters, no rudder (2026-12-10): the Pixhawk mixes CH3 throttle + CH1 steering (skid steering, SERVO1_FUNCTION 73). Forward only: stick down = stopped. |
| Pixhawk **MAIN OUT 3** | **RIGHT** motor ESC signal | SERVO3_FUNCTION 74. Steering full right with the throttle down = only the left motor runs = the boat turns on the spot. Power each ESC straight from the battery; ESC BEC: only ONE red wire to the servo rail. |
| Pixhawk **MAIN OUT 4** | scoop servo | CH5 knob, smoothed to half speed by `scoop.lua` on the Pixhawk's SD card (`SCOOP_SPEED` 50); lifts by itself when the camera sees plastic come in (Auto scoop, below). |
| Pixhawk **AUX OUT 1** | relay board **IN** | Relay board VCC/GND from the servo rail. |
| ESP32 **D23** | LED + buzzer relay **IN** | Relay VCC → ESP32 **VIN** (5 V), GND → ESP32 GND. Battery (+) → LED (+) and buzzer (+); LED (−) and buzzer (−) → relay **NO**; relay **COM** → battery (−). |
| Turbidity probe **OUT** (blue) | **10 kΩ** → ESP32 **D34**, and D34 → **20 kΩ** → GND | The divider is a must: the probe gives up to 4.5 V, the ESP32 pin takes 3.3 V. Probe VCC (red) → ESP32 **VIN**, GND (black) → ESP32 GND. Switch on the probe's board on **A**. |
| ESP32 **USB** and Pixhawk **USB** | **USB OTG hub** → boat phone | One OTG hub with 2+ ports. The phone asks "allow USB access" once for each. |
| ESC BEC / separate 5–6 V BEC | Pixhawk **servo rail** (+ and −) | The Pixhawk does **not** power the servo rail. Servos and relay need this. |
| Power module | Pixhawk **POWER** | Powers the Pixhawk itself. |
| Pixhawk **USB** | USB OTG hub → boat phone | **OTG hub, or OTG adapter + normal USB cable.** A plain C-to-C cable usually does not work. |

Only one BEC may feed the rail. If both ESCs have BECs, pull the red wire out of one ESC's plug.

## 2. Transmitter (FS-i6)

| Channel | Control | What it does |
|---|---|---|
| CH1 | right stick left/right | fins |
| CH3 | left stick up/down | throttle (forward only) |
| CH5 | VRA knob | scoop, **always** by hand, in every mode |
| CH6 | switch | **UP = MANUAL** (you drive, laptop locked out). **DOWN = HOLD**: the laptop captain or a mission may drive |

- **Arming:** CH6 UP, throttle fully down, hold the fin stick fully **right** for 2 s.
  **Disarm:** throttle down, fin stick fully **left** for 2 s. Only the transmitter can arm. The app never can.
- **Failsafe (FS-i6 > System > Failsafe):** set **CH3 only**, to the lowest throttle (about 900 µs).
  Do **not** set a failsafe on CH6.
- **The FS-i6 always wins.** Flip CH6 UP at any time to take over at once.

## 3. Parameters: one click

1. Plug the Pixhawk into the **laptop** USB (directly, not through the phone).
2. Double-click **`SETUP_PIXHAWK.bat`** in the main folder.

It saves a backup and writes all the boat settings. It works out the radio-dependent ones
(throttle trim, failsafe value) from your calibration. Then it reads every value back,
restarts the Pixhawk and prints the pre-arm report.

- It refuses to write while the boat is armed.
- It never changes your calibrations.
- Your own tuning of CRUISE_SPEED, CRUISE_THROTTLE, WP_RADIUS and ATC_TURN_MAX_G is kept.
  It only sets them while they are still at the factory value.

Backups and reports go to `boat-hub/pixhawk/`. To restore an old setup, load a `backup_*.param` in Mission Planner.

Without the script, you can do it by hand in Mission Planner: Config > Full Parameter List >
**Load from file** `boat-hub/pixhawk/varuna_boat.param` > Write Params > reboot. Then set
SERVO3_TRIM = SERVO3_MIN, RC3_TRIM = RC3_MIN, and FS_THR_VALUE = RC3_MIN − 50.

## 4. Using it

Start everything with **`START_VARUNA.bat`**. On the boat phone, open **VARUNA Boat Link 4.0**
and allow location and camera. The phone should say *LINKED*.

### Pool (10×6 ft, no GPS needed)
The app's **captain** drives. The hub sets the Pixhawk to MANUAL and sends stick commands on CH1 and CH3.
CH5 stays on your knob.

**First, the captain learns your boat** (once, and again after you change the boat).
It won't drive until it has learned. On the Boat tab, use the **Captain learns the boat** card:
1. CH6 UP, arm, press **Start learning**.
2. Drive by hand for 2–3 minutes:
   - straight runs;
   - gentle and hard turns, both left and right;
   - slow (under 30 %) and fast (40 %+);
   - if you can, keep a bottle in the camera's view while turning.

   The bars fill up as you go.
3. Press **Train captain**. In about a second it tells you:
   - how fast the boat turns at each throttle;
   - how late it reacts (link included);
   - how quickly it settles a 40° turn.

What it learns: how hard the rudder turns the boat at each throttle (it bites more at high RPM), the delays,
the fin trim that keeps it straight, and the camera's field of view and picture delay.
It then trains its steering on that model, with the numbers varied so it still works when the real boat differs a bit.

**Then it drives:**
1. CH6 UP, arm.
2. CH6 DOWN.
3. In the app, press **Start**.

The captain steers by the Pixhawk's gyro: each camera picture only tells it *which way* the plastic is.
So camera and link delays don't make it weave, and it keeps going straight by itself.
On a big turn it may raise the throttle up to 1.5× your throttle limit (never above 60 %) for at most 1 s,
because the rudder needs the propeller blowing hard to turn the boat.

The phone drops the laptop's commands the moment CH6 goes UP, or if it loses the receiver.
**Forget** on the card starts learning over (the old learning is kept in `boat-hub/captain/old_*`).

### Outdoors (GPS mission, the Pixhawk drives itself)
1. In the app, open **Mission** > the big switch at top-left > **Boat — anywhere, phone GPS**.
2. Plan it the way you would in Mission Planner or QGroundControl:
   - Click the map to add waypoints; drag them to move.
   - Click a **+** between two waypoints to insert one.
   - Per waypoint you can set: type (waypoint / loiter), hold seconds, new speed, brushes on/off.
   - Mission options: speed, end (HOLD or return home), repeat, brushes on all the way.
   - Save, import or export `.waypoints` files (they open in Mission Planner and QGC).
3. **Write to boat.** The plan is uploaded and read back to check it.
4. CH6 UP, arm, then CH6 DOWN. Press **Start** and confirm.
   You can start from any waypoint. **Pause** holds the boat; **Carry on** resumes.

The relay (brushes) is switched **by the Pixhawk** inside the mission (AUX OUT 1).
If the laptop link or the radio drops **during a mission**, the mission carries on and ends as planned.
If the radio drops outside a mission, the boat goes to HOLD. Flip CH6 UP at any time to take over.

### The ESP32 (LED + buzzer, turbidity probe)
Flash `boat-esp32/varuna_esp32_phone/varuna_esp32_phone.ino` once (Arduino IDE, board **ESP32 Dev Module**).
No Wi-Fi or passwords. Plug it into the OTG hub with the Pixhawk; the phone screen then shows
`ESP32: OK ... relay off  turbidity probe 4.10 V`.
- **Alert** buttons in the app (Boat tab, Boat Vision) flash + beep the LED strip and buzzer for the set time
  (250 ms on / 200 ms off). Stop turns it off.
- *Blink LED strip & sound buzzer when the boat camera sees plastic*: one alert each time the captain locks on.
- Safety: if the phone goes quiet for 5 s the ESP32 turns the relay off by itself; an alert always ends by itself.

### Auto scoop (the camera lifts the scoop)
With **Auto scoop ON** (Boat tab), when the boat camera sees plastic it was following on the water come
into the scoop (the bottom band of the picture), the Pixhawk lifts the scoop by itself: to `SCOOP_LIFT`
(set from the hub's `scoop_up_us`, 1000), holds it `SCOOP_HOLD_S` (1.5 s), then goes back to where the
CH5 knob is. It works while you drive with the FS-i6 and while the captain drives.
- **The FS-i6 always wins:** moving the CH5 knob during a lift ends it at once. If the knob already holds
  the scoop up, nothing happens. No RC override is used.
- One lift per bottle, at most one every 4 s. Never for a box touching a person, a weak box, or something
  that only ever appears in the scoop band (a part of the boat, a splash).
- Needs the new `scoop.lua`: run `SETUP_PIXHAWK.bat` once with the Pixhawk on the laptop's USB. Until then
  the Boat tab events say so. `SCOOP_AUTO` 0 in Mission Planner turns it off on the Pixhawk itself.
- If it lifts the wrong way (the scoop goes DOWN), swap `scoop_up_us` / `scoop_down_us` in hub_config.json.

### Water quality (turbidity probe)
The probe is read by the **ESP32** (D34, through the divider) and reaches the app through the phone.
(Older wiring, the probe on the Pixhawk's ADC 6.6V port as "battery 2", still works when no ESP32 is plugged in.)
The probe gives about 4 V in clear water, lower when cloudier, about 0 V when unplugged.

In the app, open the **Water Quality** tab:
- live turbidity in NTU (lower = clearer), the probe voltage, and a graph of the last 10 minutes;
- a map of where each reading was taken (when the phone has a GPS fix);
- **Save a reading here** averages 10 s and stores it as one sample;
- **Calibrate**: put the probe in clean bottled water and press *Probe is in clear water*.
  A second sample of known NTU makes it more exact.

Everything is stored on the laptop in `boat-hub/water/`, one CSV per day (time, position, NTU, volts),
and can be downloaded from the tab.

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| Phone says *waiting for the Pixhawk* | Check the OTG adapter. Re-plug the USB and accept the "open VARUNA Boat Link" prompt. |
| "PreArm: GPS" | Go outside and wait for the phone to show a fix (3D). Location permission must be on. |
| Relay works backwards | Change RELAY1_INVERTED 1 ↔ 0 (Mission Planner), or re-run the script. |
| Boat turns the wrong way | The left / right ESC wires are swapped: swap MAIN OUT 1 and 3 (don't use SERVOx_REVERSED on a forward-only ESC). |
| One motor spins backwards | Swap any two of its three motor wires. The props are a LH + RH pair: each must push water backwards. |
| Motors / ESCs get hot | The 2200 KV motors with 62 mm props in water pull a lot more current than in air. Keep `max_throttle_pct` (hub_config, default 40) low; check with a watt meter: stay under ~25 A per 30 A ESC. |
| ESC beeps and won't start | Redo the radio calibration, then re-run `SETUP_PIXHAWK.bat` (it fixes the throttle trim). |
| Boat won't arm | Read the pre-arm lines in the setup report, or in the app's messages. |
| Water Quality says *ESP32 not connected* | ESP32 plugged into the OTG hub? Phone shows the ESP32 line? Install **VARUNA Boat Link 4.1**. Allow USB access on the phone. |
| Water Quality says *the probe reads 0 V* | Check the probe's 3 wires to the ESP32 (VIN, GND, OUT → 10k → D34 → 20k → GND) and its A/D switch on **A**. |
| LED / buzzer never switch | Relay IN on **D23**, VCC on **VIN**. If it works backwards, set `RELAY_ACTIVE_LOW = false` in the sketch. |
| Phone says *ESP32 on USB but silent* | The ESP32 has a different sketch: flash `varuna_esp32_phone.ino`. |

`boat-esp32/varuna_esp32_phone` is the only ESP32 sketch the boat uses.
