package ai.varuna.boatlink;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;
import android.location.GnssStatus;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * VARUNA Boat Link 4.1 (2026-12-03): the phone on the boat, on the Pixhawk's USB (OTG).
 * With a USB OTG hub the boat ESP32 is on it too (LED + buzzer relay, turbidity probe):
 * see Esp32Link. Its data and commands: http://<phone>:8080/esp32.json, /esp32/alert?ms=8000,
 * /esp32/on, /esp32/off.
 *
 *  - The phone's GPS -> the Pixhawk as GPS_INPUT (the Pixhawk has no GPS of its own;
 *    GPS_TYPE = 14 MAV). It has its own compass.
 *  - The Pixhawk's MAVLink <-> TCP port 5760 on Wi-Fi / Tailscale: the laptop's boat
 *    hub (and Mission Planner, if wanted) connects here. Up to 4 connections.
 *  - SAFETY: a laptop RC override (stick command) only reaches the Pixhawk while the
 *    FS-i6's CH6 switch is DOWN (read from the Pixhawk's RC_CHANNELS). CH6 UP, or no
 *    fresh RC_CHANNELS, and the phone drops it and hands the sticks back at once.
 *  - Laptop link lost while the Pixhawk is in GUIDED (driven by the laptop) -> HOLD.
 *    AUTO missions go on: the Pixhawk drives those by itself.
 *  - The back camera as MJPEG on http://<phone>:8080/video, only while somebody watches.
 *
 * Every part starts again by itself: Pixhawk unplugged and plugged back, Wi-Fi
 * dropped, laptop reconnecting, camera lost.
 */
public class LinkService extends Service {
    static final int MAV_PORT = 5760, HTTP_PORT = 8080, BAUD = 115200;
    static final int GPS_SYS = 254, GPS_COMP = 220;     // our id on the Pixhawk's link (220 = GPS)
    static final int GCS_SYS = 255, PHONE_COMP = 191;   // RC override release: ArduPilot only takes it from SYSID_MYGCS
    static final int PILOT_SWITCH_US = 1230;            // CH6 at or below this = UP = the pilot (MODE1 range)
    static final long RC_FRESH_MS = 1500;
    static final long WATCHDOG_MS = 6000;
    private static final String CHANNEL = "link";

    static volatile LinkService instance;

    private volatile boolean running;
    private PowerManager.WakeLock wake;
    private WifiManager.WifiLock wifiLock;
    private UsbManager usbManager;
    private volatile UsbSerial usb;
    volatile Esp32Link esp32;
    private long lastEspPermissionAsk;
    private final BlockingQueue<byte[]> toPixhawk = new ArrayBlockingQueue<>(512);
    private final List<Client> clients = new CopyOnWriteArrayList<>();
    private ServerSocket mavServer, httpServer;
    private CameraStream camera;
    private LocationManager locationManager;
    private HandlerThread gpsThread;
    private final Mav.Splitter fromPixhawk = new Mav.Splitter();
    private int gpsSeq, cmdSeq;
    private long lastPermissionAsk, lastRateAsk, lastReleaseAt;
    private final AtomicInteger viewers = new AtomicInteger();
    private volatile long lastViewerMs;
    private final long startedMs = SystemClock.elapsedRealtime();

    // ---- status (the screen and /status.json)
    volatile String usbState = "looking for the Pixhawk";
    volatile long lastHeartbeat, bytesIn, bytesOut;
    volatile String fcMode = "-";
    volatile boolean fcArmed;
    volatile int fcSys = 1, fcGpsFix = -1, fcGpsSats = -1;
    volatile float fcSpeed = Float.NaN, fcBattV = Float.NaN;
    volatile int fcBattPct = -1;
    volatile double fcLat = Double.NaN, fcLng = Double.NaN;
    volatile int rcCh6 = 0, rcCount = -1;
    volatile long rcAt;
    volatile long overridesPassed, overridesBlocked;
    volatile String gpsState = "waiting for GPS";
    volatile Location lastFix;
    volatile int satsUsed = -1;
    volatile long gpsSent, lastGpsSent;
    volatile long lastLaptopFrame, holdSentAt;
    volatile String watchdogNote = "";
    private final java.util.ArrayDeque<String> fcWarnings = new java.util.ArrayDeque<>();

    // ---- the AI captain ON THE PHONE (5.0): drives with the laptop and the app off
    volatile BoatBrain brain;
    volatile Detector detector;
    volatile String brainNote = "loading", detectorNote = "loading";
    volatile long detectFrames;
    volatile double detectFps;
    volatile long previewUntil;                         // the screen is open: run the camera AI to show it works
    private final java.util.ArrayDeque<String> captainLog = new java.util.ArrayDeque<>();
    private long lastParamAsk;
    private int paramsGot;
    static final String[] DRIVE_PARAMS = {"RC1_MIN", "RC1_TRIM", "RC1_MAX", "RC3_TRIM", "RC3_MAX", "FS_THR_VALUE"};

    // ------------------------------------------------------------------ lifecycle
    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        instance = this;
        goForeground();
        if (!running) {
            running = true;
            PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
            wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "varuna:boatlink");
            wake.acquire();
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
            @SuppressWarnings("deprecation")
            int mode = Build.VERSION.SDK_INT >= 29 ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY
                    : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
            wifiLock = wm.createWifiLock(mode, "varuna:boatlink");
            wifiLock.acquire();
            usbManager = (UsbManager) getSystemService(USB_SERVICE);
            esp32 = new Esp32Link(usbManager, this::askEspPermission);
            thread("usb-read", this::usbLoop);
            thread("esp32", () -> esp32.loop(() -> running));
            thread("usb-write", this::usbWriter);
            thread("mav-server", this::mavServerLoop);
            thread("http-server", this::httpServerLoop);
            thread("watchdog", this::watchdogLoop);
            thread("camera-idle", this::idleLoop);
            loadBrain();
            thread("captain", this::captainLoop);
            thread("camera-ai", this::detectLoop);
            startGps();
        } else if (locationManager == null) {
            startGps();                                 // location allowed since the first start
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        closeQuietly(mavServer);
        closeQuietly(httpServer);
        for (Client c : clients) c.close();
        UsbSerial u = usb;
        if (u != null) u.close();
        stopCamera();
        if (locationManager != null) {
            try {
                locationManager.removeUpdates(gpsListener);
                locationManager.unregisterGnssStatusCallback(gnssCallback);
            } catch (Exception ignored) {
            }
        }
        if (gpsThread != null) gpsThread.quitSafely();
        if (wake != null && wake.isHeld()) wake.release();
        if (wifiLock != null && wifiLock.isHeld()) wifiLock.release();
        instance = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void goForeground() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(new NotificationChannel(CHANNEL, "Boat link", NotificationManager.IMPORTANCE_LOW));
        }
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CHANNEL)
                : new Notification.Builder(this);
        Notification n = b.setContentTitle("VARUNA Boat Link is running")
                .setContentText("AI captain on the phone; Pixhawk, GPS and camera to the laptop")
                .setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentIntent(open)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 29) {
            int types = ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE;
            if (granted(Manifest.permission.ACCESS_FINE_LOCATION)) types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION;
            if (Build.VERSION.SDK_INT >= 30 && granted(Manifest.permission.CAMERA))
                types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA;
            try {
                startForeground(1, n, types);
            } catch (Exception e) {
                startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
            }
        } else {
            startForeground(1, n);
        }
    }

    private boolean granted(String perm) {
        return checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED;
    }

    private void thread(String name, Runnable r) {
        Thread t = new Thread(() -> {
            while (running) {
                try {
                    r.run();
                } catch (Throwable e) {
                    SystemClock.sleep(1000);            // never let a part die: run it again
                }
                if (running) SystemClock.sleep(200);
            }
        }, name);
        t.setDaemon(true);
        t.start();
    }

    private static void closeQuietly(java.io.Closeable c) {
        try {
            if (c != null) c.close();
        } catch (IOException ignored) {
        }
    }

    // ------------------------------------------------------------------ Pixhawk on USB
    private UsbDevice findDevice() {
        for (UsbDevice d : usbManager.getDeviceList().values()) if (UsbSerial.isPixhawk(d)) return d;
        return null;
    }

    private void askEspPermission(UsbDevice d) {
        long now = SystemClock.elapsedRealtime();
        if (now - lastEspPermissionAsk < 15000) return;
        lastEspPermissionAsk = now;
        int fl = Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0;
        Intent i = new Intent("ai.varuna.boatlink.USB_PERMISSION").setPackage(getPackageName());
        usbManager.requestPermission(d, PendingIntent.getBroadcast(this, 1, i, fl));
    }

    private void usbLoop() {
        UsbDevice d = findDevice();
        if (d == null) {
            usbState = "Pixhawk not plugged in (USB OTG cable / hub)";
            SystemClock.sleep(1000);
            return;
        }
        if (!usbManager.hasPermission(d)) {
            usbState = "allow USB access on the phone screen";
            long now = SystemClock.elapsedRealtime();
            if (now - lastPermissionAsk > 15000) {
                lastPermissionAsk = now;
                int fl = Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0;
                Intent i = new Intent("ai.varuna.boatlink.USB_PERMISSION").setPackage(getPackageName());
                usbManager.requestPermission(d, PendingIntent.getBroadcast(this, 0, i, fl));
            }
            SystemClock.sleep(1000);
            return;
        }
        UsbSerial u;
        try {
            u = UsbSerial.open(usbManager, d, BAUD);
        } catch (IOException e) {
            usbState = "USB: " + e.getMessage();
            SystemClock.sleep(1500);
            return;
        }
        usb = u;
        usbState = "Pixhawk on USB";
        byte[] buf = new byte[16384];
        try {
            while (running) {
                int n = u.read(buf, 200);
                if (n <= 0) continue;
                bytesIn += n;
                byte[] chunk = new byte[n];
                System.arraycopy(buf, 0, chunk, 0, n);
                for (Client c : clients) c.send(chunk);
                watchPixhawk(chunk);
            }
        } catch (IOException e) {
            usbState = "Pixhawk unplugged - waiting for it";
        } finally {
            usb = null;
            u.close();
            toPixhawk.clear();
        }
    }

    private void usbWriter() {
        while (running) {
            byte[] f;
            try {
                f = toPixhawk.poll(500, TimeUnit.MILLISECONDS);
            } catch (InterruptedException e) {
                return;
            }
            if (f == null) continue;
            UsbSerial u = usb;
            if (u == null) continue;                    // not connected: dropped
            try {
                u.write(f);
                bytesOut += f.length;
            } catch (IOException e) {
                SystemClock.sleep(100);
            }
        }
    }

    /** Whole frames only, so the laptop's and the GPS's messages never interleave. */
    private void sendToPixhawk(byte[] frame) {
        if (usb == null) return;
        if (!toPixhawk.offer(frame)) {
            toPixhawk.poll();                           // full: drop the oldest
            toPixhawk.offer(frame);
        }
    }

    boolean pixhawkTalking() {
        return usb != null && lastHeartbeat != 0 && SystemClock.elapsedRealtime() - lastHeartbeat < 3000;
    }

    private void watchPixhawk(byte[] chunk) {
        for (byte[] f : fromPixhawk.feed(chunk, 0, chunk.length, SystemClock.elapsedRealtime())) {
            int id = Mav.msgId(f);
            if (id == 0 && Mav.compId(f) == 1) {          // HEARTBEAT from the autopilot
                ByteBuffer p = Mav.payload(f, 9);
                long custom = p.getInt(0) & 0xffffffffL;
                int type = p.get(4) & 0xff;
                if (type == 6) continue;                // a ground station, not the Pixhawk
                fcMode = Mav.roverMode(custom);
                fcArmed = (p.get(6) & 0x80) != 0;
                fcSys = Mav.sysId(f);
                BoatBrain bb = brain;
                if (bb != null) bb.setLink(true, fcMode, fcArmed);
                boolean first = lastHeartbeat == 0 || SystemClock.elapsedRealtime() - lastHeartbeat > 5000;
                lastHeartbeat = SystemClock.elapsedRealtime();
                if (first || lastHeartbeat - lastRateAsk > 10000) askRates();
            } else if (Mav.compId(f) != 1) {
                continue;                               // only the autopilot's own reports below
            } else if (id == Mav.RC_CHANNELS_ID) {      // RC_CHANNELS: the CH6 switch (who drives)
                ByteBuffer p = Mav.payload(f, 42);
                rcCh6 = p.getShort(4 + 5 * 2) & 0xffff;
                rcCount = p.get(40) & 0xff;
                rcAt = SystemClock.elapsedRealtime();
                BoatBrain bb = brain;
                if (bb != null) bb.feedRc(rcAt / 1000.0, p.getShort(4 + 2 * 2) & 0xffff, rcCh6, rcCount);
            } else if (id == 24) {                      // GPS_RAW_INT
                ByteBuffer p = Mav.payload(f, 30);
                fcGpsFix = p.get(28) & 0xff;
                int s = p.get(29) & 0xff;
                fcGpsSats = s == 255 ? 0 : s;
                BoatBrain bb = brain;
                if (bb != null) bb.feedFix(fcGpsFix);
            } else if (id == 33) {                      // GLOBAL_POSITION_INT
                ByteBuffer p = Mav.payload(f, 28);
                int lat = p.getInt(4), lon = p.getInt(8);
                if (lat != 0 || lon != 0) {
                    fcLat = lat / 1e7;
                    fcLng = lon / 1e7;
                }
                BoatBrain bb = brain;
                if (bb != null) bb.feedGps(SystemClock.elapsedRealtime() / 1000.0, fcGpsFix, fcLat, fcLng,
                        p.getShort(20) / 100.0, p.getShort(22) / 100.0);
            } else if (id == 74) {                      // VFR_HUD
                ByteBuffer p = Mav.payload(f, 20);
                fcSpeed = p.getFloat(4);
                BoatBrain bb = brain;
                if (bb != null) bb.feedCompass(p.getShort(16));
            } else if (id == 1) {                       // SYS_STATUS
                ByteBuffer p = Mav.payload(f, 31);
                int mv = p.getShort(14) & 0xffff;
                fcBattV = mv == 0xffff || mv == 0 ? Float.NaN : mv / 1000f;
                fcBattPct = p.get(30);
                BoatBrain bb = brain;
                if (bb != null) bb.feedBattery(fcBattPct);
            } else if (id == 30) {                      // ATTITUDE: the gyro the pool captain steers by
                ByteBuffer p = Mav.payload(f, 28);
                BoatBrain bb = brain;
                if (bb != null) bb.feedAttitude(SystemClock.elapsedRealtime() / 1000.0, p.getInt(0) & 0xffffffffL, p.getFloat(24));
            } else if (id == 27) {                      // RAW_IMU: the accelerometer = the wall guard's bump sensor
                ByteBuffer p = Mav.payload(f, 26);
                BoatBrain bb = brain;
                if (bb != null) bb.feedImu(SystemClock.elapsedRealtime() / 1000.0, p.getShort(8), p.getShort(10));
            } else if (id == 22) {                      // PARAM_VALUE: the stick calibration
                ByteBuffer p = Mav.payload(f, 25);
                byte[] nm = new byte[16];
                p.position(8);
                p.get(nm);
                int len = 0;
                while (len < 16 && nm[len] != 0) len++;
                String name = new String(nm, 0, len, StandardCharsets.US_ASCII);
                BoatBrain bb = brain;
                for (String want : DRIVE_PARAMS) if (want.equals(name) && bb != null) {
                    bb.feedParam(name, p.getFloat(0));
                    paramsGot |= 1 << java.util.Arrays.asList(DRIVE_PARAMS).indexOf(name);
                }
            } else if (id == 253) {                     // STATUSTEXT
                ByteBuffer p = Mav.payload(f, 51);
                int sev = p.get(0) & 0xff;
                byte[] t = new byte[50];
                p.position(1);
                p.get(t);
                int len = 0;
                while (len < 50 && t[len] != 0) len++;
                String text = new String(t, 0, len, StandardCharsets.US_ASCII).trim();
                if (sev <= 4 && !text.isEmpty()) {      // warnings and worse
                    synchronized (fcWarnings) {
                        fcWarnings.addLast(new java.text.SimpleDateFormat("HH:mm:ss", Locale.US)
                                .format(new java.util.Date()) + " " + text);
                        while (fcWarnings.size() > 5) fcWarnings.removeFirst();
                    }
                }
            }
        }
    }

    /** What this phone itself needs from the Pixhawk (whatever the laptop asks for). */
    private void askRates() {
        lastRateAsk = SystemClock.elapsedRealtime();
        int[][] want = {{65, 100000}, {24, 1000000}, {33, 200000}, {1, 1000000}, {74, 200000},
                {30, 40000}, {27, 25000}};                 // + ATTITUDE 25 Hz, RAW_IMU 40 Hz: the phone's captain
        for (int[] w : want) {
            byte[] p = Mav.commandLongPayload(Mav.MAV_CMD_SET_MESSAGE_INTERVAL, fcSys, 1, w[0], w[1]);
            sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GPS_SYS, 190, Mav.COMMAND_LONG_ID, Mav.COMMAND_LONG_CRC_EXTRA, p));
        }
    }

    // ------------------------------------------------------------------ the FS-i6 always wins
    /** A laptop stick command may go to the Pixhawk only with CH6 DOWN (AI) and fresh RC data. */
    boolean overrideAllowed() {
        return rcAt != 0 && SystemClock.elapsedRealtime() - rcAt < RC_FRESH_MS && rcCount > 0
                && rcCh6 > PILOT_SWITCH_US && rcCh6 != 65535;
    }

    /** Hand CH1 / CH3 / CH5 back to the receiver (sent as the GCS: ArduPilot takes overrides only from it). */
    private void releaseSticks() {
        long now = SystemClock.elapsedRealtime();
        if (now - lastReleaseAt < 300) return;
        lastReleaseAt = now;
        byte[] p = Mav.rcOverridePayload(fcSys, 1, Mav.RC_RELEASE, Mav.RC_IGNORE, Mav.RC_RELEASE, Mav.RC_IGNORE,
                Mav.RC_RELEASE, Mav.RC_IGNORE, Mav.RC_IGNORE, Mav.RC_IGNORE);
        sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GCS_SYS, PHONE_COMP, Mav.RC_OVERRIDE_ID, Mav.RC_OVERRIDE_CRC_EXTRA, p));
    }

    private void fromLaptop(byte[] f) {
        if (Mav.msgId(f) == Mav.RC_OVERRIDE_ID) {
            ByteBuffer p = Mav.payload(f, 18);
            boolean takes = false;                      // does it set (not release / ignore) any channel?
            for (int i = 0; i < 8; i++) {
                int v = p.getShort(i * 2) & 0xffff;
                if (v != Mav.RC_IGNORE && v != Mav.RC_RELEASE) takes = true;
            }
            if (takes && !overrideAllowed()) {
                overridesBlocked++;
                releaseSticks();
                return;
            }
            if (takes) {
                overridesPassed++;
                BoatBrain bb = brain;
                if (bb != null) bb.laptopDriving(SystemClock.elapsedRealtime() / 1000.0);
            }
        }
        sendToPixhawk(f);
        lastLaptopFrame = SystemClock.elapsedRealtime();
    }

    // ------------------------------------------------------------------ the AI captain on the phone
    private void loadBrain() {
        if (brain != null) return;
        Captain pool = null, river = null;
        StringBuilder err = new StringBuilder();
        try (java.io.InputStream in = getAssets().open("captain_pool_twin.bin")) {
            pool = Captain.load(in);
        } catch (Exception e) {
            err.append("pool captain: ").append(e.getMessage()).append(". ");
        }
        try (java.io.InputStream in = getAssets().open("captain_twin.bin")) {
            river = Captain.load(in);
        } catch (Exception e) {
            err.append("river captain: ").append(e.getMessage()).append(". ");
        }
        if (pool == null && river == null) {
            brainNote = "no captain could be loaded: " + err;
            return;
        }
        BoatBrain b = new BoatBrain(pool, river);
        android.content.SharedPreferences sp = getSharedPreferences("captain", MODE_PRIVATE);
        b.place = sp.getString("place", "pool");
        b.enabled = sp.getBoolean("enabled", true);
        brain = b;
        brainNote = err.length() == 0 ? "ready" : err.toString();
        new Thread(() -> {
            try {
                detector = new Detector(this);
                detectorNote = "ready";
            } catch (Throwable e) {
                detectorNote = "the camera AI could not start: " + e;
            }
        }, "detector-load").start();
    }

    void setCaptainPlace(String place) {
        BoatBrain b = brain;
        if (b == null) return;
        b.place = place;
        getSharedPreferences("captain", MODE_PRIVATE).edit().putString("place", place).apply();
    }

    void setCaptainEnabled(boolean on) {
        BoatBrain b = brain;
        if (b == null) return;
        b.enabled = on;
        getSharedPreferences("captain", MODE_PRIVATE).edit().putBoolean("enabled", on).apply();
    }

    /** The captain needs the camera: it has the boat (or the screen is showing the camera AI). */
    private boolean cameraWanted() {
        BoatBrain b = brain;
        return (b != null && b.session) || SystemClock.elapsedRealtime() < previewUntil;
    }

    /** 20 times a second: the captain's tick -> stick commands (as the GCS) and mode changes. */
    private void captainLoop() {
        long next = SystemClock.elapsedRealtime();
        while (running) {
            next += 50;
            BoatBrain b = brain;
            if (b != null) {
                long nowMs = SystemClock.elapsedRealtime();
                b.setLink(pixhawkTalking(), fcMode, fcArmed);
                BoatBrain.Out o = b.tick(nowMs / 1000.0);
                if (o.any() && usb != null) {
                    int[] ch = new int[8];
                    for (int i = 0; i < 8; i++) ch[i] = o.ch[i] < 0 ? Mav.RC_IGNORE : o.ch[i];
                    byte[] p = Mav.rcOverridePayload(fcSys, 1, ch);
                    sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GCS_SYS, PHONE_COMP, Mav.RC_OVERRIDE_ID, Mav.RC_OVERRIDE_CRC_EXTRA, p));
                }
                if (o.mode != null && usb != null) {
                    int m = "MANUAL".equals(o.mode) ? 0 : Mav.ROVER_HOLD;
                    byte[] p = Mav.commandLongPayload(Mav.MAV_CMD_DO_SET_MODE, fcSys, 1, 1f, m);
                    sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GPS_SYS, 190, Mav.COMMAND_LONG_ID, Mav.COMMAND_LONG_CRC_EXTRA, p));
                }
                for (String ev : b.takeEvents()) {
                    synchronized (captainLog) {
                        captainLog.addLast(new java.text.SimpleDateFormat("HH:mm:ss", Locale.US).format(new java.util.Date()) + " " + ev);
                        while (captainLog.size() > 6) captainLog.removeFirst();
                    }
                }
                askDriveParams(nowMs);
            }
            long wait = next - SystemClock.elapsedRealtime();
            if (wait > 0) SystemClock.sleep(wait);
            else if (wait < -1000) next = SystemClock.elapsedRealtime();
        }
    }

    /** The stick calibration, so a stick command means what the FS-i6's stick means (asked until known). */
    private void askDriveParams(long nowMs) {
        if (!pixhawkTalking() || paramsGot == (1 << DRIVE_PARAMS.length) - 1 || nowMs - lastParamAsk < 3000) return;
        lastParamAsk = nowMs;
        for (int i = 0; i < DRIVE_PARAMS.length; i++) {
            if ((paramsGot & (1 << i)) != 0) continue;
            ByteBuffer p = ByteBuffer.allocate(20).order(java.nio.ByteOrder.LITTLE_ENDIAN);
            p.putShort((short) -1);                         // param_index -1: by name
            p.put((byte) fcSys);
            p.put((byte) 1);
            byte[] nm = DRIVE_PARAMS[i].getBytes(StandardCharsets.US_ASCII);
            p.put(nm, 0, Math.min(16, nm.length));
            sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GPS_SYS, 190, 20, 214, p.array()));
        }
    }

    /** The camera AI: frames -> plastic boxes -> the captain (only while it needs them). */
    private void detectLoop() {
        BoatBrain b = brain;
        Detector d = detector;
        if (b == null || d == null || !cameraWanted() || !granted(Manifest.permission.CAMERA)) {
            SystemClock.sleep(300);
            return;
        }
        CameraStream c = camera();
        if (c == null) return;
        long[] seq = {0};
        long last = 0, t0 = SystemClock.elapsedRealtime(), n = 0;
        while (running && cameraWanted()) {
            lastViewerMs = SystemClock.elapsedRealtime();
            byte[] f;
            try {
                f = c.next(last, 2000, seq);
            } catch (InterruptedException e) {
                return;
            }
            if (f == null) {
                if (camera != c) return;                    // reopened: start again
                continue;
            }
            last = seq[0];
            long grabbed = SystemClock.elapsedRealtime();
            List<float[]> boxes;
            try {
                boxes = d.detect(f);
            } catch (Exception e) {
                detectorNote = "camera AI error: " + e.getMessage();
                SystemClock.sleep(500);
                continue;
            }
            long done = SystemClock.elapsedRealtime();
            b.seen(done / 1000.0, boxes, (done - grabbed) / 1000.0 + 0.03);
            detectFrames++;
            n++;
            if (done - t0 > 3000) {
                detectFps = n * 1000.0 / (done - t0);
                t0 = done;
                n = 0;
            }
            detectorNote = "ready";
        }
    }

    String captainText() {
        BoatBrain b = brain;
        StringBuilder s = new StringBuilder();
        if (b == null) return "AI CAPTAIN (on this phone): " + brainNote;
        s.append(b.screenText());
        Detector d = detector;
        s.append("\n  camera AI: ");
        if (d == null) s.append(detectorNote);
        else if (!cameraWanted()) s.append("ready (runs when the captain has the boat)");
        else s.append(String.format(Locale.US, "%d plastic in view (best %.2f), %d ms a picture, %.1f a second",
                    d.lastCount, d.lastBest, d.lastMs, detectFps));
        if (paramsGot != (1 << DRIVE_PARAMS.length) - 1 && pixhawkTalking()) s.append("\n  reading the stick calibration from the Pixhawk...");
        synchronized (captainLog) {
            for (String e : captainLog) s.append("\n  ").append(e);
        }
        return s.toString();
    }

    // ------------------------------------------------------------------ laptop link watchdog
    private void watchdogLoop() {
        SystemClock.sleep(500);
        if (!pixhawkTalking()) return;
        long now = SystemClock.elapsedRealtime();
        long quiet = lastLaptopFrame == 0 ? Long.MAX_VALUE : now - lastLaptopFrame;
        if ("GUIDED".equals(fcMode) && quiet > WATCHDOG_MS && now - holdSentAt > 2000) {
            holdSentAt = now;
            byte[] p = Mav.commandLongPayload(Mav.MAV_CMD_DO_SET_MODE, fcSys, 1, 1f, Mav.ROVER_HOLD);
            sendToPixhawk(Mav.frame2(cmdSeq++ & 0xff, GPS_SYS, 190, Mav.COMMAND_LONG_ID, Mav.COMMAND_LONG_CRC_EXTRA, p));
            watchdogNote = new java.text.SimpleDateFormat("HH:mm:ss", Locale.US).format(new java.util.Date())
                    + " laptop link lost in GUIDED - HOLD sent";
        }
    }

    // ------------------------------------------------------------------ laptop connections (TCP 5760)
    private void mavServerLoop() {
        try (ServerSocket ss = new ServerSocket()) {
            ss.setReuseAddress(true);
            ss.bind(new InetSocketAddress(MAV_PORT));
            mavServer = ss;
            while (running) {
                Socket s = ss.accept();
                s.setTcpNoDelay(true);
                s.setKeepAlive(true);
                if (clients.size() >= 4) clients.get(0).close();   // too many: drop the oldest
                Client c = new Client(s);
                clients.add(c);
                c.start();
            }
        } catch (IOException e) {
            SystemClock.sleep(1000);
        }
    }

    /** One laptop connection: frames in -> Pixhawk; Pixhawk bytes -> out, never blocking the USB reader. */
    private final class Client {
        final Socket sock;
        final BlockingQueue<byte[]> out = new ArrayBlockingQueue<>(256);
        final Mav.Splitter split = new Mav.Splitter();
        volatile boolean open = true;
        volatile long lastOk = SystemClock.elapsedRealtime();

        Client(Socket s) {
            sock = s;
        }

        void start() {
            Thread r = new Thread(this::readLoop, "client-in");
            Thread w = new Thread(this::writeLoop, "client-out");
            r.setDaemon(true);
            w.setDaemon(true);
            r.start();
            w.start();
        }

        void send(byte[] chunk) {
            if (!open) return;
            if (!out.offer(chunk)) {
                // The laptop isn't taking data: drop it (MAVLink copes); give up after 10 s.
                if (SystemClock.elapsedRealtime() - lastOk > 10000) close();
            }
        }

        private void readLoop() {
            byte[] buf = new byte[4096];
            try (InputStream in = sock.getInputStream()) {
                int n;
                while (open && (n = in.read(buf)) > 0) {
                    for (byte[] f : split.feed(buf, 0, n, SystemClock.elapsedRealtime())) fromLaptop(f);
                }
            } catch (IOException ignored) {
            } finally {
                close();
            }
        }

        private void writeLoop() {
            try {
                OutputStream os = sock.getOutputStream();
                byte[] batch = new byte[16384];
                while (open) {
                    byte[] first = out.poll(500, TimeUnit.MILLISECONDS);
                    if (first == null) {
                        lastOk = SystemClock.elapsedRealtime();
                        continue;
                    }
                    int n = 0;                          // send what's queued together: fewer Wi-Fi packets
                    byte[] c = first;
                    while (c != null) {
                        if (n + c.length > batch.length) {
                            os.write(batch, 0, n);
                            n = 0;
                        }
                        if (c.length > batch.length) {
                            os.write(c);
                        } else {
                            System.arraycopy(c, 0, batch, n, c.length);
                            n += c.length;
                        }
                        c = out.poll();
                    }
                    if (n > 0) os.write(batch, 0, n);
                    os.flush();
                    lastOk = SystemClock.elapsedRealtime();
                }
            } catch (Exception ignored) {
            } finally {
                close();
            }
        }

        void close() {
            if (!open) return;
            open = false;
            clients.remove(this);
            closeQuietly(sock);
        }
    }

    // ------------------------------------------------------------------ phone GPS -> Pixhawk
    private final LocationListener gpsListener = new LocationListener() {
        @Override
        public void onLocationChanged(Location loc) {
            onFix(loc);
        }

        @Override
        public void onProviderEnabled(String provider) {
            gpsState = "waiting for GPS";
        }

        @Override
        public void onProviderDisabled(String provider) {
            gpsState = "phone Location is OFF - turn it on";
        }

        @Override
        @SuppressWarnings("deprecation")
        public void onStatusChanged(String provider, int status, Bundle extras) {
        }
    };

    private final GnssStatus.Callback gnssCallback = new GnssStatus.Callback() {
        @Override
        public void onSatelliteStatusChanged(GnssStatus status) {
            int used = 0;
            for (int i = 0; i < status.getSatelliteCount(); i++) if (status.usedInFix(i)) used++;
            satsUsed = used;
        }
    };

    @SuppressLint("MissingPermission")
    private void startGps() {
        if (!granted(Manifest.permission.ACCESS_FINE_LOCATION)) {
            gpsState = "no location permission (allow it in the app)";
            return;
        }
        locationManager = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        gpsThread = new HandlerThread("gps");
        gpsThread.start();
        Handler h = new Handler(gpsThread.getLooper());
        try {
            if (!locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                gpsState = "phone Location is OFF - turn it on";
            }
            locationManager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 200, 0f, gpsListener,
                    gpsThread.getLooper());
            locationManager.registerGnssStatusCallback(gnssCallback, h);
        } catch (Exception e) {
            gpsState = "GPS: " + e.getMessage();
        }
    }

    private void onFix(Location loc) {
        lastFix = loc;
        float acc = loc.hasAccuracy() ? loc.getAccuracy() : 99f;
        gpsState = String.format(Locale.US, "fix, %.1f m accuracy", acc);
        sendGpsInput(loc);
    }

    /** GPS_INPUT for this fix (no heading: the Pixhawk has its own compass). */
    private void sendGpsInput(Location loc) {
        float acc = loc.hasAccuracy() ? loc.getAccuracy() : 99f;
        // GPS time (GPS_INPUT wants GPS week + ms of week; GPS = UTC + 18 s leap seconds).
        long gpsMs = loc.getTime() - 315964800000L + 18000L;
        int week = (int) (gpsMs / 604800000L);
        long weekMs = gpsMs % 604800000L;
        int ignore = Mav.IGNORE_VEL_VERT | Mav.IGNORE_VERTICAL_ACCURACY;
        float vn = 0, ve = 0;
        if (loc.hasSpeed() && loc.hasBearing()) {
            double b = Math.toRadians(loc.getBearing());
            vn = (float) (loc.getSpeed() * Math.cos(b));
            ve = (float) (loc.getSpeed() * Math.sin(b));
        } else if (!(loc.hasSpeed() && loc.getSpeed() < 0.2f)) {
            ignore |= Mav.IGNORE_VEL_HORIZ;             // (standing still = 0, 0)
        }
        float speedAcc = 0;
        if (Build.VERSION.SDK_INT >= 26 && loc.hasSpeedAccuracy()) speedAcc = loc.getSpeedAccuracyMetersPerSecond();
        else ignore |= Mav.IGNORE_SPEED_ACCURACY;
        double alt = loc.hasAltitude() ? loc.getAltitude() : 0;
        if (Build.VERSION.SDK_INT >= 34 && loc.hasMslAltitude()) alt = loc.getMslAltitudeMeters();
        if (!loc.hasAltitude()) ignore |= Mav.IGNORE_ALT;
        float hdop = Math.max(0.7f, acc / 5f);
        int sats = satsUsed >= 0 ? satsUsed : (acc < 10 ? 10 : 6);
        int fix = acc <= 50 ? 3 : 2;
        byte[] payload = Mav.gpsInputPayload(loc.getTime() * 1000L, 0, ignore, weekMs, week, fix,
                (int) Math.round(loc.getLatitude() * 1e7), (int) Math.round(loc.getLongitude() * 1e7),
                (float) alt, hdop, hdop * 1.5f, vn, ve, 0f, speedAcc, acc, 0f, Math.min(sats, 255), 0);
        sendToPixhawk(Mav.frame2(gpsSeq++ & 0xff, GPS_SYS, GPS_COMP, Mav.GPS_INPUT_ID, Mav.GPS_INPUT_CRC_EXTRA, payload));
        if (usb != null) {
            gpsSent++;
            lastGpsSent = SystemClock.elapsedRealtime();
        }
    }

    // ------------------------------------------------------------------ camera: on while watched
    private synchronized CameraStream camera() {
        if (camera == null && granted(Manifest.permission.CAMERA)) {
            camera = new CameraStream(this);
            camera.start();
        }
        return camera;
    }

    private synchronized void stopCamera() {
        if (camera != null) camera.stop();
        camera = null;
    }

    /** Close the camera 15 s after the last viewer left (cooler phone, longer battery). */
    private void idleLoop() {
        SystemClock.sleep(2000);
        if (viewers.get() == 0 && camera != null && SystemClock.elapsedRealtime() - lastViewerMs > 15000 && !cameraWanted())
            stopCamera();
    }

    // ------------------------------------------------------------------ HTTP (8080)
    private void httpServerLoop() {
        try (ServerSocket ss = new ServerSocket()) {
            ss.setReuseAddress(true);
            ss.bind(new InetSocketAddress(HTTP_PORT));
            httpServer = ss;
            while (running) {
                Socket s = ss.accept();
                Thread t = new Thread(() -> serve(s), "http");
                t.setDaemon(true);
                t.start();
            }
        } catch (IOException e) {
            SystemClock.sleep(1000);
        }
    }

    private void serve(Socket s) {
        try (Socket sock = s) {
            sock.setSoTimeout(5000);
            sock.setTcpNoDelay(true);
            BufferedReader r = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.US_ASCII));
            String line = r.readLine();
            if (line == null) return;
            String[] parts = line.split(" ");
            String path = parts.length > 1 ? parts[1] : "/";
            while ((line = r.readLine()) != null && !line.isEmpty()) { /* headers: not needed */ }
            OutputStream os = sock.getOutputStream();
            if (path.startsWith("/video")) {
                streamVideo(sock, os);
            } else if (path.startsWith("/shot.jpg")) {
                lastViewerMs = SystemClock.elapsedRealtime();
                CameraStream c = camera();
                byte[] f = c == null ? null : c.next(-1, 4000, new long[1]);
                if (f == null) reply(os, "503 Service Unavailable", "text/plain", "no camera frame".getBytes());
                else reply(os, "200 OK", "image/jpeg", f);
            } else if (path.startsWith("/esp32")) {
                reply(os, "200 OK", "application/json", esp32Http(path).getBytes(StandardCharsets.UTF_8));
            } else if (path.startsWith("/captain.json")) {
                BoatBrain bb = brain;
                reply(os, "200 OK", "application/json", (bb == null ? "{\"loaded\":false,\"why\":\"" + brainNote.replace("\"", "'") + "\"}"
                        : bb.statusJson()).getBytes(StandardCharsets.UTF_8));
            } else if (path.startsWith("/status.json")) {
                reply(os, "200 OK", "application/json", statusJson().getBytes(StandardCharsets.UTF_8));
            } else {
                String page = "<html><head><meta name='viewport' content='width=device-width'></head><body style='background:#0a1622;color:#fff;font-family:sans-serif'>"
                        + "<h3>VARUNA Boat Link 5.0</h3><pre>" + statusText() + "</pre><img src='/video' style='max-width:100%'></body></html>";
                reply(os, "200 OK", "text/html; charset=utf-8", page.getBytes(StandardCharsets.UTF_8));
            }
        } catch (Exception ignored) {
            // the viewer went away
        }
    }

    private void streamVideo(Socket sock, OutputStream os) throws IOException, InterruptedException {
        if (!granted(Manifest.permission.CAMERA)) {
            reply(os, "503 Service Unavailable", "text/plain", "camera not allowed on the phone".getBytes());
            return;
        }
        if (viewers.get() >= 4) {
            reply(os, "503 Service Unavailable", "text/plain", "too many viewers".getBytes());
            return;
        }
        viewers.incrementAndGet();
        try {
            CameraStream c = camera();
            sock.setSoTimeout(0);
            os.write(("HTTP/1.0 200 OK\r\nCache-Control: no-cache\r\nConnection: close\r\n"
                    + "Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n").getBytes());
            long[] seq = {0};
            long last = 0;
            while (running && c != null) {
                lastViewerMs = SystemClock.elapsedRealtime();
                byte[] f = c.next(last, 5000, seq);
                if (f == null) {
                    if (camera != c) c = camera();   // the camera was reopened
                    continue;
                }
                last = seq[0];
                os.write(("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + f.length + "\r\n\r\n").getBytes());
                os.write(f);
                os.write("\r\n".getBytes());
                os.flush();
            }
        } finally {
            viewers.decrementAndGet();
            lastViewerMs = SystemClock.elapsedRealtime();
        }
    }

    /** /esp32.json (status), /esp32/alert?ms=8000, /esp32/on, /esp32/off -> the ESP32's status. */
    private String esp32Http(String path) {
        Esp32Link e = esp32;
        if (e == null) return "{\"connected\":false,\"sent\":false}";
        boolean sent = true;
        if (path.startsWith("/esp32/alert")) {
            long ms = 8000;
            int q = path.indexOf("ms=");
            if (q >= 0) {
                try {
                    ms = (long) Double.parseDouble(path.substring(q + 3).split("&")[0]);
                } catch (Exception ignored) {
                }
            }
            sent = e.alert(ms);
        } else if (path.startsWith("/esp32/on")) {
            sent = e.on();
        } else if (path.startsWith("/esp32/off")) {
            sent = e.off();
        }
        String j = e.json();
        return j.substring(0, j.length() - 1) + ",\"sent\":" + sent + "}";
    }

    private static void reply(OutputStream os, String status, String type, byte[] body) throws IOException {
        os.write(("HTTP/1.0 " + status + "\r\nContent-Type: " + type + "\r\nContent-Length: " + body.length
                + "\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").getBytes());
        os.write(body);
        os.flush();
    }

    // ------------------------------------------------------------------ status
    int viewerCount() {
        return viewers.get();
    }

    int laptopCount() {
        return clients.size();
    }

    String whoDrives() {
        if (!pixhawkTalking()) return "-";
        if (rcAt == 0 || SystemClock.elapsedRealtime() - rcAt > RC_FRESH_MS || rcCount == 0) return "NO RADIO SIGNAL";
        return rcCh6 <= PILOT_SWITCH_US ? "FS-i6 (CH6 UP)" : "AI (CH6 DOWN)";
    }

    String statusText() {
        long now = SystemClock.elapsedRealtime();
        StringBuilder b = new StringBuilder();
        b.append("PIXHAWK: ");
        if (pixhawkTalking()) {
            b.append(fcMode).append(fcArmed ? "  ARMED" : "  disarmed");
            b.append("\n  driving: ").append(whoDrives()).append(String.format(Locale.US, "  (CH6 %d us)", rcCh6));
            b.append(String.format(Locale.US, "\n  Pixhawk GPS: fix %d, %d sats", Math.max(fcGpsFix, 0), Math.max(fcGpsSats, 0)));
            if (!Float.isNaN(fcBattV)) b.append(String.format(Locale.US, "   battery %.1f V", fcBattV));
        } else {
            b.append(usbState);
        }
        Esp32Link e = esp32;
        b.append("\nESP32: ").append(e == null ? "-" : e.text());
        b.append("\nPHONE GPS: ").append(gpsState);
        if (satsUsed >= 0) b.append(String.format(Locale.US, ", %d satellites", satsUsed));
        if (gpsSent > 0) b.append(String.format(Locale.US, "\n  sent to the Pixhawk: %d fixes (last %.0f s ago)",
                gpsSent, (now - lastGpsSent) / 1000.0));
        b.append(String.format(Locale.US, "\nLAPTOP: %d connected", clients.size()));
        if (lastLaptopFrame != 0) b.append(String.format(Locale.US, " (last %.0f s ago)", (now - lastLaptopFrame) / 1000.0));
        if (overridesBlocked > 0) b.append(String.format(Locale.US, "\n  stick commands blocked (CH6 UP / no radio): %d", overridesBlocked));
        if (!watchdogNote.isEmpty()) b.append("\n  ").append(watchdogNote);
        CameraStream c = camera;
        b.append("\nCAMERA: ");
        if (!granted(Manifest.permission.CAMERA)) b.append("not allowed (give camera permission)");
        else if (c == null) b.append("waiting for the laptop (opens when it watches)");
        else b.append(c.state()).append(String.format(Locale.US, "  %s  %.0f fps", c.size(), c.fps()));
        b.append(String.format(Locale.US, "  viewers %d", viewers.get()));
        b.append("\n\n").append(captainText());
        synchronized (fcWarnings) {
            if (!fcWarnings.isEmpty()) {
                b.append("\nPIXHAWK SAYS:");
                for (String w : fcWarnings) b.append("\n  ").append(w);
            }
        }
        b.append("\n\nADDRESSES (MAVLink TCP ").append(MAV_PORT).append(", camera http://<address>:").append(HTTP_PORT).append("/video):");
        for (String a : addresses()) b.append("\n  ").append(a);
        b.append("\n  Tailscale name: varuna-boat");
        return b.toString();
    }

    String statusJson() {
        CameraStream c = camera;
        Location f = lastFix;
        return String.format(Locale.US, "{\"app\":\"VARUNA Boat Link\",\"version\":\"5.0.0\",\"pixhawk\":%b,\"usb\":\"%s\","
                        + "\"mode\":\"%s\",\"armed\":%b,\"ch6\":%d,\"who\":\"%s\",\"laptops\":%d,"
                        + "\"phone_gps\":\"%s\",\"phone_lat\":%s,\"phone_lng\":%s,\"gps_sent\":%d,"
                        + "\"camera\":\"%s\",\"camera_fps\":%.1f,\"viewers\":%d,\"uptime_s\":%d,\"esp32\":%s}",
                pixhawkTalking(), usbState.replace("\"", "'"), fcMode, fcArmed, rcCh6, whoDrives(), clients.size(),
                gpsState.replace("\"", "'"), f == null ? "null" : String.format(Locale.US, "%.7f", f.getLatitude()),
                f == null ? "null" : String.format(Locale.US, "%.7f", f.getLongitude()), gpsSent,
                c == null ? "idle" : c.state().replace("\"", "'"), c == null ? 0.0 : c.fps(), viewers.get(),
                (SystemClock.elapsedRealtime() - startedMs) / 1000, esp32 == null ? "null" : esp32.json())
                .replaceFirst("}$", ",\"captain\":" + (brain == null ? "null" : brain.statusJson()) + "}");
    }

    static List<String> addresses() {
        List<String> out = new ArrayList<>();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InetAddress a : Collections.list(ni.getInetAddresses()))
                    if (a instanceof Inet4Address) out.add(a.getHostAddress() + "  (" + ni.getName() + ")");
            }
        } catch (Exception ignored) {
        }
        // Tailscale (100.x) first: that is the one the laptop uses.
        out.sort((x, y) -> Boolean.compare(!x.startsWith("100."), !y.startsWith("100.")));
        return out;
    }
}
