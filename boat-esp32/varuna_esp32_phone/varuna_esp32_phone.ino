// VARUNA boat ESP32 (2026-12-03): the LED + buzzer relay and the turbidity probe,
// on the boat phone's USB through a USB OTG hub (the Pixhawk is on the same hub).
// The phone app (VARUNA Boat Link 4.1) talks to it; the laptop reaches it through the phone.
//
// Board: "ESP32 Dev Module" (CH340 or CP2102 USB chip). No Wi-Fi, no passwords.
//
// WIRING
//   ESP32 USB              -> USB OTG hub -> boat phone   (power + data)
//
//   Relay module (5 V, the LED strip + buzzer):
//     ESP32 D23            -> relay IN
//     ESP32 VIN (5 V)      -> relay VCC
//     ESP32 GND            -> relay GND
//     Battery (+)          -> LED strip (+) and buzzer (+)
//     LED strip (-) and buzzer (-) -> relay NO
//     relay COM            -> Battery (-)
//
//   Turbidity probe board (DFRobot SEN0189 / TS-300B, switch on "A" = analog):
//     probe VCC (red)      -> ESP32 VIN (5 V)
//     probe GND (black)    -> ESP32 GND
//     probe OUT (blue)     -> 10 kOhm -> ESP32 D34 -> 20 kOhm -> GND
//                             (the divider: the probe gives up to 4.5 V, the ESP32 takes 3.3 V max.
//                              NEVER wire OUT straight to D34.)
//
// TO THE PHONE (115200 baud, one line every 250 ms):
//   $VR,<fw>,<probe volts>,<relay 0/1>,<alert ms left>,<uptime s>
// FROM THE PHONE (one command per line):
//   ALERT <ms>   flash + beep (250 ms on, 200 ms off) for that long (max 60 s)
//   ON / OFF     relay steady on / everything off
//   HB           "the phone is still there" (sent every second)
// Safety: no line from the phone for 5 s -> the relay goes OFF (a steady ON never
// sticks after the phone or the cable is gone). An alert stops by itself.
//
// LED on the board: off = idle | on = relay on | short blink every 2 s = phone talking.

#include <esp_task_wdt.h>

const char *FW = "1";
const int RELAY_PIN = 23;            // D23 -> relay IN
const bool RELAY_ACTIVE_LOW = true;  // the usual blue 5 V relay modules switch ON at LOW
const int PROBE_PIN = 34;            // D34 (ADC1, input only): the probe through the divider
const float PROBE_DIVIDER = 1.5f;    // (10k + 20k) / 20k: probe volts = pin volts x 1.5
const int ONBOARD_LED = 2;

const unsigned long REPORT_MS = 250;
const unsigned long PHONE_SILENT_MS = 5000;
const unsigned long ALERT_MAX_MS = 60000;
const unsigned long BEEP_ON_MS = 250, BEEP_OFF_MS = 200;

bool relayOn = false;          // what the relay is doing right now
bool steadyOn = false;         // ON command (held while the phone is there)
unsigned long alertUntil = 0;  // 0 = no alert
unsigned long alertStart = 0;
unsigned long lastFromPhone = 0;
unsigned long lastReport = 0;
float probeV = 0.0f;
char line[48];
int lineLen = 0;

void setRelay(bool on) {
  if (on == relayOn) return;
  relayOn = on;
  if (on) {
    pinMode(RELAY_PIN, OUTPUT);
    digitalWrite(RELAY_PIN, RELAY_ACTIVE_LOW ? LOW : HIGH);
  } else if (RELAY_ACTIVE_LOW) {
    pinMode(RELAY_PIN, INPUT);       // floating: the module's pull-up keeps it fully OFF
  } else {
    pinMode(RELAY_PIN, OUTPUT);
    digitalWrite(RELAY_PIN, LOW);
  }
}

void allOff() {
  steadyOn = false;
  alertUntil = 0;
  setRelay(false);
}

void command(const char *c) {
  lastFromPhone = millis();
  if (strncmp(c, "ALERT", 5) == 0) {
    long ms = atol(c + 5);
    if (ms <= 0) ms = 8000;
    if ((unsigned long)ms > ALERT_MAX_MS) ms = ALERT_MAX_MS;
    steadyOn = false;
    alertStart = millis();
    alertUntil = alertStart + (unsigned long)ms;
    if (alertUntil == 0) alertUntil = 1;
  } else if (strcmp(c, "ON") == 0) {
    alertUntil = 0;
    steadyOn = true;
  } else if (strcmp(c, "OFF") == 0 || strcmp(c, "STOP") == 0) {
    allOff();
  }
  // "HB" and anything else: only proves the phone is there
}

void readPhone() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      line[lineLen] = 0;
      if (lineLen > 0) command(line);
      lineLen = 0;
    } else if (lineLen < (int)sizeof(line) - 1) {
      line[lineLen++] = ch;
    } else {
      lineLen = 0;                   // garbage: drop it
    }
  }
}

void readProbe() {
  // 32 samples, calibrated millivolts (the ESP32's own ADC correction)
  uint32_t mv = 0;
  for (int i = 0; i < 32; i++) mv += analogReadMilliVolts(PROBE_PIN);
  float v = (mv / 32.0f) / 1000.0f * PROBE_DIVIDER;
  probeV = probeV <= 0.01f ? v : probeV * 0.7f + v * 0.3f;   // gentle smoothing
}

void updateRelay() {
  unsigned long now = millis();
  bool phoneThere = lastFromPhone != 0 && now - lastFromPhone < PHONE_SILENT_MS;
  if (!phoneThere) steadyOn = false;              // phone gone: no steady ON
  if (alertUntil != 0 && (long)(now - alertUntil) >= 0) alertUntil = 0;
  if (alertUntil != 0) {
    unsigned long t = (now - alertStart) % (BEEP_ON_MS + BEEP_OFF_MS);
    setRelay(t < BEEP_ON_MS);
  } else {
    setRelay(steadyOn);
  }
}

void report() {
  unsigned long now = millis();
  unsigned long left = alertUntil ? alertUntil - now : 0;
  Serial.printf("$VR,%s,%.3f,%d,%lu,%lu\n", FW, probeV, relayOn ? 1 : 0, left, now / 1000);
}

void boardLed() {
  unsigned long now = millis();
  bool phoneThere = lastFromPhone != 0 && now - lastFromPhone < PHONE_SILENT_MS;
  bool on = relayOn || (phoneThere && now % 2000 < 80);
  digitalWrite(ONBOARD_LED, on ? HIGH : LOW);
}

void setup() {
  pinMode(ONBOARD_LED, OUTPUT);
  relayOn = true;                    // force the first setRelay(false) to run
  setRelay(false);
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetPinAttenuation(PROBE_PIN, ADC_11db);   // 0 .. ~3.1 V on the pin
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t wdt = {.timeout_ms = 8000, .idle_core_mask = 0, .trigger_panic = true};
  esp_task_wdt_reconfigure(&wdt);
#else
  esp_task_wdt_init(8, true);
#endif
  esp_task_wdt_add(NULL);            // hung for 8 s -> restart (relay starts OFF again)
  Serial.printf("VARUNA ESP32 %s: relay D23, turbidity D34\n", FW);
}

void loop() {
  esp_task_wdt_reset();
  readPhone();
  updateRelay();
  if (millis() - lastReport >= REPORT_MS) {
    lastReport = millis();
    readProbe();
    report();
  }
  boardLed();
  delay(5);
}
