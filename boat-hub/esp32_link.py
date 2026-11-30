"""
The boat ESP32 (LED + buzzer relay, turbidity probe), reached through the boat phone.

The ESP32 is on the phone's USB through a USB OTG hub, next to the Pixhawk
(sketch: boat-esp32/varuna_esp32_phone). VARUNA Boat Link 4.1 talks to it and
serves it on the phone's HTTP port:

    GET <phone>/esp32.json             -> {"connected", "probe_v", "relay", "alert_left_ms", ...}
    GET <phone>/esp32/alert?ms=8000    -> flash + beep for 8 s
    GET <phone>/esp32/on | /esp32/off  -> relay steady on / everything off

This polls the status twice a second (the turbidity volts come from here) and
sends the commands. A command never waits more than 3 s.
"""

import threading
import time

import requests

POLL_S = 0.5
FRESH_S = 3.0


class PhoneEsp32:
    def __init__(self, url_fn):
        self.url_fn = url_fn
        self.lock = threading.Lock()
        self.s = {}                  # the phone's last /esp32.json
        self.t = 0.0                 # when it last answered
        self.error = "not checked yet"
        self.old_app = False         # the phone answered but has no /esp32 (Boat Link older than 4.1)
        threading.Thread(target=self._run, daemon=True, name="phone-esp32").start()

    def _url(self, path):
        return self.url_fn().rstrip("/") + path

    def _run(self):
        while True:
            try:
                r = requests.get(self._url("/esp32.json"), timeout=2)
                j = r.json() if r.headers.get("content-type", "").startswith("application/json") else None
                with self.lock:
                    if j is None:
                        self.old_app = True
                        self.error = "the boat phone has an old VARUNA Boat Link: install 4.1"
                    else:
                        self.old_app = False
                        self.s, self.t = j, time.time()
                        self.error = "" if j.get("connected") else (j.get("state") or "ESP32 not connected")
            except Exception:  # noqa: BLE001
                with self.lock:
                    self.error = "boat phone not reachable (open VARUNA Boat Link)"
            time.sleep(POLL_S)

    # -- state
    def connected(self):
        with self.lock:
            return bool(self.s.get("connected")) and time.time() - self.t < FRESH_S

    def probe_volts(self):
        """(volts, why_not)."""
        with self.lock:
            fresh = time.time() - self.t < FRESH_S
            if not fresh or not self.s.get("connected"):
                return None, f"ESP32: {self.error or 'not connected'}"
            v = self.s.get("probe_v")
            return (float(v) if v is not None else None), ("" if v is not None else "ESP32 sends no probe reading")

    def status(self):
        with self.lock:
            ok = bool(self.s.get("connected")) and time.time() - self.t < FRESH_S
            return {"connected": ok, "relay": bool(ok and self.s.get("relay")),
                    "alert_left_s": round((self.s.get("alert_left_ms") or 0) / 1000) if ok else 0,
                    "probe_v": self.s.get("probe_v") if ok else None, "fw": self.s.get("fw"),
                    "message": "" if ok else (self.error or "ESP32 not connected")}

    # -- commands: (ok, message)
    def _cmd(self, path):
        try:
            j = requests.get(self._url(path), timeout=3).json()
        except Exception:  # noqa: BLE001
            return False, "boat phone not reachable (open VARUNA Boat Link)"
        with self.lock:
            self.s, self.t = j, time.time()
        if not j.get("connected") or not j.get("sent", True):
            return False, f"ESP32 not connected: {j.get('state') or 'plug it into the USB OTG hub on the boat phone'}"
        return True, ""

    def alert(self, secs):
        secs = max(0.5, min(float(secs or 8), 60.0))
        ok, msg = self._cmd(f"/esp32/alert?ms={int(secs * 1000)}")
        return ok, (f"LED + buzzer on for {secs:g} s" if ok else msg)

    def on(self):
        ok, msg = self._cmd("/esp32/on")
        return ok, ("LED + buzzer relay on" if ok else msg)

    def off(self):
        ok, msg = self._cmd("/esp32/off")
        return ok, ("LED + buzzer off" if ok else msg)
