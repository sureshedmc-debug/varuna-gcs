package ai.varuna.boatlink;

import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;
import android.os.SystemClock;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;

/**
 * The boat ESP32 on the phone's USB (through a USB OTG hub, next to the Pixhawk):
 * the LED + buzzer relay and the turbidity probe. Sketch: boat-esp32/varuna_esp32_phone.
 *
 * ESP32 -> phone, 4 lines a second:  $VR,<fw>,<probe volts>,<relay 0/1>,<alert ms left>,<uptime s>
 * phone -> ESP32:                   ALERT <ms> | ON | OFF | HB (every second)
 * The ESP32 turns the relay off by itself if the phone goes quiet for 5 s.
 */
final class Esp32Link {
    static final int BAUD = 115200;
    static final long FRESH_MS = 2000;

    interface Permission {
        /** Ask the user for USB access to this device (rate-limited by the caller). */
        void ask(UsbDevice d);
    }

    private final UsbManager um;
    private final Permission permission;
    private final BlockingQueue<String> commands = new ArrayBlockingQueue<>(16);
    private volatile UsbSerial port;

    volatile String state = "ESP32 not plugged in (USB OTG hub)";
    volatile String firmware = "";
    volatile float probeVolts = Float.NaN;
    volatile boolean relay;
    volatile long alertLeftMs, lastLineAt, lines;

    Esp32Link(UsbManager um, Permission permission) {
        this.um = um;
        this.permission = permission;
    }

    boolean talking() {
        return port != null && lastLineAt != 0 && SystemClock.elapsedRealtime() - lastLineAt < FRESH_MS;
    }

    /** Queue a command for the ESP32 (false = not connected). */
    boolean send(String cmd) {
        if (port == null) return false;
        if (!commands.offer(cmd)) {
            commands.poll();
            commands.offer(cmd);
        }
        return true;
    }

    boolean alert(long ms) {
        return send("ALERT " + Math.max(500, Math.min(ms, 60000)));
    }

    boolean on() {
        return send("ON");
    }

    boolean off() {
        return send("OFF");
    }

    static UsbDevice find(UsbManager um) {
        for (UsbDevice d : um.getDeviceList().values()) if (UsbSerial.isEsp32(d)) return d;
        return null;
    }

    /** One connection: find, open, read lines / write commands until it is unplugged. */
    void loop(java.util.function.BooleanSupplier running) {
        UsbDevice d = find(um);
        if (d == null) {
            state = "ESP32 not plugged in (USB OTG hub)";
            SystemClock.sleep(1000);
            return;
        }
        if (!um.hasPermission(d)) {
            state = "allow USB access for the ESP32 on the phone screen";
            permission.ask(d);
            SystemClock.sleep(1000);
            return;
        }
        UsbSerial u;
        try {
            u = UsbSerial.open(um, d, BAUD);
        } catch (IOException e) {
            state = "ESP32 USB: " + e.getMessage();
            SystemClock.sleep(1500);
            return;
        }
        port = u;
        state = "ESP32 on USB, waiting for its data";
        commands.clear();
        StringBuilder line = new StringBuilder();
        byte[] buf = new byte[1024];
        long lastHb = 0;
        try {
            while (running.getAsBoolean()) {
                long now = SystemClock.elapsedRealtime();
                String c;
                while ((c = commands.poll()) != null) {
                    u.write((c + "\n").getBytes(StandardCharsets.US_ASCII));
                    lastHb = now;
                }
                if (now - lastHb >= 1000) {
                    u.write("HB\n".getBytes(StandardCharsets.US_ASCII));
                    lastHb = now;
                }
                int n = u.read(buf, 100);
                for (int i = 0; i < n; i++) {
                    char ch = (char) (buf[i] & 0xff);
                    if (ch == '\n') {
                        parse(line.toString().trim());
                        line.setLength(0);
                    } else if (ch != '\r' && line.length() < 200) {
                        line.append(ch);
                    }
                }
                if (lastLineAt != 0 && now - lastLineAt > 5000) state = "ESP32 on USB but silent (wrong sketch?)";
            }
        } catch (IOException e) {
            state = "ESP32 unplugged - waiting for it";
        } finally {
            port = null;
            u.close();
            relay = false;
            alertLeftMs = 0;
        }
    }

    private void parse(String s) {
        if (!s.startsWith("$VR,")) return;              // boot messages etc.
        String[] p = s.split(",");
        if (p.length < 6) return;
        try {
            firmware = p[1];
            probeVolts = Float.parseFloat(p[2]);
            relay = "1".equals(p[3]);
            alertLeftMs = Long.parseLong(p[4]);
            lastLineAt = SystemClock.elapsedRealtime();
            lines++;
            state = "ESP32 OK";
        } catch (NumberFormatException ignored) {
            // a damaged line: skip it
        }
    }

    String text() {
        if (!talking()) return state;
        return String.format(Locale.US, "OK (fw %s)  relay %s%s  turbidity probe %.2f V", firmware,
                relay ? "ON" : "off", alertLeftMs > 0 ? String.format(Locale.US, " (alert %.0f s)", alertLeftMs / 1000.0) : "",
                probeVolts);
    }

    String json() {
        boolean ok = talking();
        long age = lastLineAt == 0 ? -1 : SystemClock.elapsedRealtime() - lastLineAt;
        return String.format(Locale.US, "{\"connected\":%b,\"state\":\"%s\",\"fw\":\"%s\",\"probe_v\":%s,"
                        + "\"relay\":%b,\"alert_left_ms\":%d,\"age_ms\":%d}",
                ok, state.replace("\"", "'"), firmware.replace("\"", "'"),
                ok && !Float.isNaN(probeVolts) ? String.format(Locale.US, "%.3f", probeVolts) : "null",
                ok && relay, ok ? alertLeftMs : 0, age);
    }
}
