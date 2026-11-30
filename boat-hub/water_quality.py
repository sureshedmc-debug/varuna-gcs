"""
Water quality (turbidity) for the Pixhawk boat.

Since 2026-12-03 the analog turbidity probe (DFRobot SEN0189 or similar, 0-4.5 V,
switch on "A") is on the boat ESP32 (D34 through a 10k / 20k divider), and the
ESP32 is on the boat phone's USB hub: esp32_link.PhoneEsp32 brings its volts here.
That source is used whenever the ESP32 is connected.

The older way still works as a fallback: the probe on the Pixhawk's ADC 6.6V port:

    probe VCC (red)  -> ADC 6.6V port 5V
    probe signal     -> ADC 6.6V port signal (analog pin 15)
    probe GND        -> ADC 6.6V port GND

The Pixhawk reads that pin as "battery 2" (BATT2_MONITOR 3 = voltage only,
BATT2_VOLT_PIN 15, BATT2_VOLT_MULT 1 - pixhawk_setup.py writes them), so it needs
no extra code or board. It sends the voltage in BATTERY_STATUS id 1; the hub
(PhoneMav) keeps the latest value and this module turns it into NTU.

Volts -> NTU, smoothing, clear-water calibration and the stored readings are the
old boat-pi turbidity.py (imported, not copied). On top of that every reading is
also appended to a daily CSV in boat-hub/water/ that is never trimmed, so the
history is kept for good, with the GPS position when the phone has a fix.
"""

import csv
import io
import os
import threading
import time
from pathlib import Path

from turbidity import Turbidity, quality  # boat-pi (read-only, only imported)

HERE = os.path.dirname(os.path.abspath(__file__))
WATER_DIR = Path(HERE) / "water"
STALE_S = 4.0            # a Pixhawk reading older than this = no sensor
MIN_VOLTS = 0.2          # below this the probe is unplugged (the ADC pin floats near 0)
CSV_HEAD = ["time", "unix", "lat", "lng", "gps_fix", "ntu", "volts", "quality", "calibrated"]

DEFAULTS = {
    "turbidity_enabled": True,
    "turb_divider": 1.0,          # probe volts = Pixhawk volts x this (no divider on the 6.6V port)
    "turb_clear_volts": 0.0,      # set by "Calibrate in clear water" (0 = not calibrated)
    "turb_ref_volts": 0.0,        # optional second point
    "turb_ref_ntu": 0.0,
    "turb_log_every_s": 2.0,
    "measure_s": 10.0,            # "Save a reading here": average this long
}


class PixhawkTurbidity(Turbidity):
    def __init__(self, wcfg, link, save, data_dir=WATER_DIR, esp=None):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.esp = esp                      # esp32_link.PhoneEsp32 (the probe on the boat ESP32), or None
        self.data_dir = data_dir
        self.measure = None                 # {"started", "seconds", "ntu": [], "v": []} while measuring
        self._csv_lock = threading.Lock()
        super().__init__(wcfg, data_dir, link, sim=False, save_settings=lambda patch: save())

    # -- where the volts come from: the Pixhawk, through the boat phone
    def _pixhawk_volts(self):
        """(volts, why_not) - volts None when there is no usable reading.
        The ESP32's probe first; the Pixhawk's ADC port only when the ESP32 is not there."""
        if self.esp is not None:
            v, why = self.esp.probe_volts()
            if v is not None:
                if v < MIN_VOLTS:
                    return None, ("The probe reads 0 V: check its 3 wires to the ESP32 (VIN 5 V, GND, OUT through "
                                  "the 10k / 20k divider to D34) and that the switch on the probe's board is on A")
                return v, None
            pv, pt = getattr(self.link, "water_v", (None, 0.0))
            if pv is None or time.time() - pt > STALE_S or pv < MIN_VOLTS:
                return None, why or "ESP32 not connected"
            return pv, None
        s = self.link.snapshot()
        if not s.get("fc_connected"):
            return None, "Pixhawk not connected (open VARUNA Boat Link on the boat phone)"
        v, t = getattr(self.link, "water_v", (None, 0.0))
        if v is None or time.time() - t > STALE_S:
            return None, ("The Pixhawk sends no sensor reading: run SETUP_PIXHAWK.bat once (it turns on the "
                          "ADC 6.6V port for the turbidity probe)")
        if v < MIN_VOLTS:
            return None, ("The probe reads 0 V: check its 3 wires to the Pixhawk ADC 6.6V port and that the "
                          "switch on the probe's little board is on A (analog)")
        return v, None

    def _open(self):
        v, why = self._pixhawk_volts()
        self.error = why
        return v is not None

    def _read_sensor_volts(self):
        v, why = self._pixhawk_volts()
        if v is None:
            raise OSError(why)
        return v * float(self.cfg.get("turb_divider") or 1.0)

    def _run(self):
        # the base loop, plus the "save a reading here" averaging
        while not self._stop.is_set():
            if not self.connected:
                self.connected = self._open()
                if not self.connected:
                    self._stop.wait(2)
                    continue
                self.error = None
            try:
                v = self._read_sensor_volts()
            except OSError as exc:
                self.connected = False
                self.error = str(exc)
                continue
            self._recent.append(v)
            vs = sorted(self._recent)
            self.volts = vs[len(vs) // 2]            # median: ignores bubbles and splashes
            self.ntu = round(self.to_ntu(self.volts), 1)
            self.updated = time.time()
            self._maybe_log()
            self._measure_step()
            self._stop.wait(0.5)

    # -- storage: the base track (for the map) + a daily CSV that is never trimmed
    def _maybe_log(self):
        now = time.time()
        if now - self._last_log < float(self.cfg["turb_log_every_s"]):
            return
        self._last_log = now
        s = self.link.snapshot()
        fix = s.get("gps_fix") or 0
        has_pos = s.get("lat") is not None and fix >= 2
        lat = round(s["lat"], 7) if has_pos else None
        lng = round(s["lng"], 7) if has_pos else None
        self._append({"t": round(now, 1), "lat": lat, "lng": lng, "ntu": self.ntu, "v": round(self.volts, 3)})
        self._csv_row(now, lat, lng, fix)

    def _csv_row(self, now, lat, lng, fix):
        path = self.data_dir / time.strftime("%Y-%m-%d.csv", time.localtime(now))
        row = [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), round(now, 1),
               "" if lat is None else lat, "" if lng is None else lng, fix,
               self.ntu, round(self.volts, 3), quality(self.ntu), int(self.cfg["turb_clear_volts"] > 0)]
        with self._csv_lock:
            try:
                new = not path.exists()
                with open(path, "a", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(CSV_HEAD)
                    w.writerow(row)
            except OSError:
                pass

    def days(self):
        out = []
        for p in sorted(self.data_dir.glob("????-??-??.csv"), reverse=True):
            try:
                rows = max(0, sum(1 for _ in open(p, encoding="utf-8")) - 1)
            except OSError:
                rows = 0
            out.append({"day": p.stem, "rows": rows, "kb": round(p.stat().st_size / 1024, 1)})
        return out

    def day_csv(self, day):
        if len(day) != 10 or not day.replace("-", "").isdigit():
            return None
        p = self.data_dir / f"{day}.csv"
        return p.read_text(encoding="utf-8") if p.exists() else None

    def readings_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time", "lat", "lng", "ntu", "min", "max", "volts", "samples", "quality", "reason", "calibrated"])
        for r in self.readings:
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["t"])), r.get("lat") or "",
                        r.get("lng") or "", r["ntu"], r.get("min"), r.get("max"), r.get("v"), r.get("samples"),
                        r.get("quality"), r.get("reason"), int(bool(r.get("calibrated")))])
        return buf.getvalue()

    # -- "Save a reading here": average for measure_s, then store it as one reading
    def start_measure(self, reason="operator"):
        if not self.fresh():
            raise ValueError(self.error or "No reading from the sensor yet.")
        if self.measure:
            raise ValueError("Already measuring.")
        secs = max(3.0, min(120.0, float(self.cfg.get("measure_s") or 10)))
        self.measure = {"started": time.time(), "seconds": secs, "reason": reason, "ntu": [], "v": []}
        return f"Measuring for {secs:g} s: keep the probe in the water."

    def _measure_step(self):
        m = self.measure
        if not m:
            return
        m["ntu"].append(self.ntu)
        m["v"].append(self.volts)
        if time.time() - m["started"] >= m["seconds"]:
            self.measure = None
            if m["ntu"]:
                self.last_measured = self.add_reading(m["ntu"], m["v"], m["reason"])

    def measuring(self):
        m = self.measure
        if not m:
            return None
        return {"seconds": m["seconds"], "elapsed": round(time.time() - m["started"], 1)}

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
