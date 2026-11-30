package ai.varuna.boatlink;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/**
 * The AI captain ON THE PHONE (Boat Link 5.0, 2026-12-11): no laptop, no app.
 *
 * A straight port of the laptop hub's captain - boat-hub/rl_captain.py (what the captain is
 * told), captain_guard.WallGuard (bump -> stop, turn away, drive clear; 3 in a minute = stop
 * for good) and boat_hub.BoatDrive (who may drive, MANUAL / HOLD, the motor's start kick and
 * cap, the scoop only ever fully up or down) - so it behaves like the hub, without the Wi-Fi
 * delay. Plain Java, no Android: BrainCheck runs it on the laptop against the hub's Python.
 *
 * Who drives (the FS-i6 always wins):
 *   arm with the FS-i6, flip CH6 DOWN  -> this captain has the boat ("session")
 *   CH6 UP, radio lost, disarmed       -> it lets go at once (CH1 / CH3 / CH5 back to the radio)
 *   the laptop hub sending stick commands -> it steps aside
 * In the session it WAITS (motors off, HOLD, scoop up) until the camera AI sees plastic,
 * then the trained captain drives to it and collects it, and it waits again.
 *
 * Pool or river: decided when the session starts - a GPS fix = river (the merged captain,
 * GPS + compass), no fix = the 10 x 6 ft pool (the pool captain, dead reckoning from the
 * gyro; where the boat is when CH6 goes DOWN is the start mark, facing down the pool).
 *
 * Frames as the hub: pool x down the pool / y across from the pool centre, heading from
 * "down the pool"; outdoors x north / y east from the first fix, heading from north,
 * clockwise. Body: x forward, y right. Steer + = turn right.
 */
final class BoatBrain {
    // ---- must match captain-rl (boat_sim.py, pool_sim.py, twin_world.py) and rl_captain.py
    static final float DT = 0.05f;
    static final int K_TARGETS = 4, RAMP_CAP = 6, BIN_CAP = 30;
    static final float RAY_MAX = 15f;
    static final double[] RAY_DEG = {0, 30, -30, 65, -65, 110, -110, 180};
    static final float THR_CAP = 0.4f;
    static final float POOL_L = 3.05f, POOL_W = 1.83f, START_IN = 0.55f, POOL_WP_R = 0.45f, ANCHOR_MAX = 0.6f;
    static final float SEARCH_RADIUS_M = 6f;
    static final double M_PER_DEG = 111320.0;
    static final int RAMP_LOWER = 0, RAMP_HOLD = 1, RAMP_TIP = 2;
    static final float T_MAX = 30f, THR_EXP = 1.8f, MASS = 3.4f, XU = 0.5f, XUU = 3.2f, RAMP_XUU = 2.2f;
    static final float SEEN_FORGET_S = 60f;
    // the camera (until measured, as the hub's CAM_DEFAULT): the phone at the bow, looking down a little
    static float camHeightM = 0.30f, camTiltDeg = 18f, camVfovDeg = 50f, camHfovDeg = 65f, camFwdM = 0.25f;

    // ---- boat_hub.BoatDrive
    static final int PILOT_SWITCH_US = 1230;
    static final float TWIN_MAX = 0.40f, TWIN_START = 0.15f, TWIN_KICK = 0.30f, TWIN_KICK_S = 0.3f;
    static int scoopUpUs = 1000, scoopDownUs = 2000;
    static float scoopSpeedPct = 30f;
    static final String[] GPS_MODES = {"AUTO", "RTL", "SMART_RTL", "GUIDED", "LOITER"};

    final Captain poolNet, riverNet;
    /** Where the boat is: "pool" (the 10 x 6 ft pool, no GPS), "river" (GPS + compass) or "auto" (GPS fix = river). */
    volatile String place = "pool";
    /** The switch on the phone's screen: off = this captain never takes the boat. */
    volatile boolean enabled = true;

    BoatBrain(Captain poolNet, Captain riverNet) {
        this.poolNet = poolNet;
        this.riverNet = riverNet;
        resetMemory();
    }

    // =================================================================== sensors (any thread)
    private final Object lock = new Object();
    // the Pixhawk
    private boolean fcTalking, armed;
    private String mode = "-";
    private int rcCh3, rcCh6, rcCount = -1;
    private double rcAt = -1e9;
    private float rc1Min = 1000, rc1Trim = 1500, rc1Max = 2000, rc3Trim = 1000, rc3Max = 2000, fsThr = 0;
    // the gyro, added up on the Pixhawk's own clock (as pool_pilot.YawTrack)
    private double yawHeading, yawRate, yawAt = -1e9;
    private long yawBootMs = -1;
    // GPS + compass (outdoors)
    private int gpsFix = -1;
    private double lat = Double.NaN, lng = Double.NaN, vn, ve, gpsAt = -1e9;
    private float compassDeg = Float.NaN;
    private int battPct = -1;
    private double laptopUntil = -1e9;

    void setLink(boolean talking, String fcMode, boolean fcArmed) {
        synchronized (lock) {
            fcTalking = talking;
            mode = fcMode;
            armed = fcArmed;
        }
    }

    void feedRc(double now, int ch3, int ch6, int count) {
        synchronized (lock) {
            rcCh3 = ch3;
            rcCh6 = ch6;
            rcCount = count;
            rcAt = now;
        }
    }

    /** The Pixhawk's stick calibration (PARAM_VALUE), so the overrides mean what the sticks mean. */
    void feedParam(String name, float v) {
        synchronized (lock) {
            switch (name) {
                case "RC1_MIN": rc1Min = v; break;
                case "RC1_TRIM": rc1Trim = v; break;
                case "RC1_MAX": rc1Max = v; break;
                case "RC3_TRIM": rc3Trim = v; break;
                case "RC3_MAX": rc3Max = v; break;
                case "FS_THR_VALUE": fsThr = v; break;
                default: break;
            }
        }
    }

    /** ATTITUDE: time_boot_ms and yawspeed (rad/s). */
    void feedAttitude(double now, long bootMs, float yawspeed) {
        synchronized (lock) {
            double rate = Math.toDegrees(yawspeed);
            if (yawBootMs >= 0) {
                if (bootMs <= yawBootMs && yawBootMs - bootMs < 5000) return;      // a repeat / out of order
                double dt = (bootMs - yawBootMs) / 1000.0;
                if (dt > 0 && dt < 0.5) yawHeading += 0.5 * (rate + yawRate) * dt;
            }
            yawBootMs = bootMs;
            yawRate = rate;
            yawAt = now;
        }
    }

    /** RAW_IMU: the accelerometer, milli-g - the wall guard's bump sensor. */
    void feedImu(double now, float axMg, float ayMg) {
        synchronized (lock) {
            guard.feedImu(now, axMg, ayMg);
        }
    }

    void feedGps(double now, int fix, double la, double ln, double vNorth, double vEast) {
        synchronized (lock) {
            gpsFix = fix;
            if (!Double.isNaN(la) && (la != 0 || ln != 0)) {
                lat = la;
                lng = ln;
            }
            vn = vNorth;
            ve = vEast;
            gpsAt = now;
        }
    }

    void feedFix(int fix) {
        synchronized (lock) {
            gpsFix = fix;
        }
    }

    void feedCompass(float deg) {
        synchronized (lock) {
            compassDeg = deg;
        }
    }

    void feedBattery(int pct) {
        synchronized (lock) {
            battPct = pct;
        }
    }

    /** The laptop hub sent a stick command: it drives, this captain steps aside for a moment. */
    void laptopDriving(double now) {
        synchronized (lock) {
            laptopUntil = now + 1.5;
        }
    }

    // =================================================================== the camera AI
    /**
     * Plastic the phone's camera AI sees in one picture: each {off -1 left .. 1 right edge,
     * bottom 0 top .. 1 bottom edge of the box}. frameAge = how old the picture is (s).
     */
    int seen(double now, List<float[]> boxes, double frameAge) {
        synchronized (lock) {
            detFrames++;
            if (!session) return 0;
            double[] pose = pose();
            if (pose == null) return 0;
            double c = Math.cos(pose[2]), s = Math.sin(pose[2]);
            boolean[] matched = new boolean[bottles.size()];
            int k = 0;
            for (float[] bx : boxes) {
                double[] fr = place(bx[0], bx[1]);
                if (fr == null) continue;
                double n = pose[0] + fr[0] * c - fr[1] * s, e = pose[1] + fr[0] * s + fr[1] * c;
                int best = -1;
                double bd = 0.35;
                for (int i = 0; i < bottles.size(); i++) {
                    double[] b = bottles.get(i);
                    double d = Math.hypot(b[0] - n, b[1] - e);
                    if (d < bd) {
                        best = i;
                        bd = d;
                    }
                }
                if (best >= 0) {
                    double[] b = bottles.get(best);
                    b[0] = 0.5 * (b[0] + n);
                    b[1] = 0.5 * (b[1] + e);
                    b[2] = t - frameAge;
                    b[3] = 0;
                    matched[best] = true;
                } else {
                    bottles.add(new double[]{n, e, t - frameAge, 0});
                }
                lastSight = t;
                k++;
            }
            // remembered plastic the camera should see now (well inside the picture) but doesn't:
            // a false sighting, or it drifted - forget it after a few pictures in a row
            double half = Math.toRadians(camHfovDeg / 2) * 0.8;
            Iterator<double[]> it = bottles.iterator();
            int i = 0;
            while (it.hasNext()) {
                double[] b = it.next();
                boolean m = i < matched.length && matched[i];
                i++;
                if (m) continue;
                double[] bb = body(b[0], b[1], pose[0], pose[1], pose[2]);
                double fwd = bb[0] - camFwdM;
                if (fwd > 0.6 && fwd < 4.0 && Math.abs(Math.atan2(bb[1], fwd)) < half) {
                    b[3] += 1;
                    if (b[3] >= MISSES_FORGET) it.remove();
                }
            }
            return k;
        }
    }

    static final int MISSES_FORGET = 6;

    /** (forward m, right m) of a box, from the boat's centre (rl_captain._place). */
    static double[] place(double off, double bottom) {
        double below = Math.toRadians(camTiltDeg + (bottom - 0.5) * camVfovDeg);
        if (below < Math.toRadians(2)) return null;                 // at or above the horizon: no range
        double rng = camHeightM / Math.tan(below);
        if (rng > 25) return null;
        double bearing = Math.atan(Math.max(-1, Math.min(1, off)) * Math.tan(Math.toRadians(camHfovDeg / 2)));
        return new double[]{camFwdM + rng * Math.cos(bearing), rng * Math.sin(bearing)};
    }

    // =================================================================== the captain's memory
    boolean session, pool, poolStarted;
    double t;                       // the brain's clock (s)
    private double heading0;
    float ramp;                     // where it believes the scoop is: -1 tipped .. 0 up .. 1 lowered
    private float prevThr, prevSteer;
    private int prevRamp = RAMP_HOLD;
    private final float[] rHist = new float[3], sHist = new float[2];
    final List<double[]> bottles = new ArrayList<>();       // [n, e, seen_t, misses]
    private final List<double[]> wps = new ArrayList<>();
    private int wpI;
    private double[] home;
    private double[] shore;         // pool: the walls as a polygon (x0, y0, x1, y1, ...); null outdoors
    private double lat0 = Double.NaN, lng0, cos0;
    int rampLoad, bin, caught;
    private double lastSight = -1e9;
    double px, py, ppsi, pu;
    int bumps;
    private double lastEscape;
    private boolean homeFlag;
    double nearest = Double.NaN;
    String goal = "-", why = "off";
    float outThr, outSteer, outLeft, outRight;
    int outRamp = RAMP_HOLD;
    long detFrames;

    private void resetMemory() {
        ramp = 0;
        prevThr = prevSteer = 0;
        prevRamp = RAMP_HOLD;
        java.util.Arrays.fill(rHist, 0);
        java.util.Arrays.fill(sHist, 0);
        bottles.clear();
        wps.clear();
        wpI = 0;
        home = null;
        shore = null;
        lat0 = Double.NaN;
        rampLoad = bin = caught = 0;
        lastSight = -1e9;
        px = py = ppsi = pu = 0;
        bumps = 0;
        lastEscape = -1e9;
        homeFlag = false;
        nearest = Double.NaN;
        poolStarted = false;
    }

    private Captain net() {
        if (pool && poolNet != null) return poolNet;
        return riverNet != null ? riverNet : poolNet;
    }

    private double[] pose() {
        if (pool) return poolStarted ? new double[]{px, py, ppsi} : null;
        if (Double.isNaN(lat0) || Double.isNaN(lat) || Float.isNaN(compassDeg)) return null;
        double[] ne = ne(lat, lng);
        return new double[]{ne[0], ne[1], Math.toRadians(compassDeg)};
    }

    private double[] ne(double la, double ln) {
        return new double[]{(la - lat0) * M_PER_DEG, (ln - lng0) * M_PER_DEG * cos0};
    }

    static double[] body(double n, double e, double x, double y, double psi) {
        double dn = n - x, de = e - y, c = Math.cos(psi), s = Math.sin(psi);
        return new double[]{dn * c + de * s, -dn * s + de * c};
    }

    private static double ray(double[] poly, double x, double y, double a) {
        if (poly == null) return RAY_MAX;
        double dx = Math.cos(a), dy = Math.sin(a), best = RAY_MAX;
        int n = poly.length / 2;
        for (int i = 0; i < n; i++) {
            double p0x = poly[2 * i], p0y = poly[2 * i + 1];
            double p1x = poly[2 * ((i + 1) % n)], p1y = poly[2 * ((i + 1) % n) + 1];
            double ex = p1x - p0x, ey = p1y - p0y, wx = p0x - x, wy = p0y - y;
            double den = dx * ey - dy * ex;
            if (Math.abs(den) < 1e-6) den = 1e-6;
            double tt = (wx * ey - wy * ex) / den, sg = (wx * dy - wy * dx) / den;
            if (tt > 0 && sg >= 0 && sg <= 1 && tt < best) best = tt;
        }
        return Math.max(0, Math.min(RAY_MAX, best));
    }

    /** Pool: the boat is on the start mark, facing down the pool (rl_captain.start_spot). */
    private void startSpot() {
        resetMemory();
        heading0 = yawHeading;
        px = -POOL_L / 2 + START_IN;
        py = 0;
        home = new double[]{px, py};
        double hx = POOL_L / 2, hy = POOL_W / 2;
        double[][] cs = {{-hx, -hy}, {hx, -hy}, {hx, hy}, {-hx, hy}};
        shore = new double[32];
        int k = 0;
        for (int i = 0; i < 4; i++) {
            double[] a = cs[i], b = cs[(i + 1) % 4];
            for (int j = 0; j < 4; j++) {
                shore[k++] = a[0] + (b[0] - a[0]) * j / 4.0;
                shore[k++] = a[1] + (b[1] - a[1]) * j / 4.0;
            }
        }
        for (int i = 0; i < 6; i++) {
            double an = 2 * Math.PI * i / 6 + Math.PI;
            wps.add(new double[]{(hx - 0.65) * Math.cos(an), (hy - 0.45) * Math.sin(an)});
        }
        poolStarted = true;
    }

    private float soc() {
        return battPct >= 0 ? Math.max(0, Math.min(1, battPct / 100f)) : 1f;
    }

    /** (stuck / the guard has the boat, touched a wall in the last second) - rl_captain._guard_inputs */
    private float[] guardInputs() {
        if (!guard.escapes.isEmpty() && guard.escapes.peekLast() > lastEscape) {
            lastEscape = guard.escapes.peekLast();
            bumps++;
            if (pool) anchor();
        }
        boolean active = guard.tripped || !"idle".equals(guard.state);
        return new float[]{active ? 1f : 0f, t - lastEscape < 1.0 ? 1f : 0f};
    }

    private void catching(double x, double y, double psi) {
        if (ramp > 0.85f) {
            Iterator<double[]> it = bottles.iterator();
            while (it.hasNext()) {
                double[] b = it.next();
                double[] bb = body(b[0], b[1], x, y, psi);
                if (0.32 < bb[0] && bb[0] < 1.02 && Math.abs(bb[1]) < 0.34 && rampLoad < RAMP_CAP) {
                    rampLoad++;
                    caught++;
                    it.remove();
                }
            }
        }
        if (ramp <= -0.95f && rampLoad > 0) {
            bin = Math.min(BIN_CAP, bin + rampLoad);
            rampLoad = 0;
        }
    }

    /** A wall: move the position guess so the boat's outline just touches the nearest wall. */
    private void anchor() {
        double low = Math.max(0, Math.min(1, ramp));
        double[] bx = {0.30, 0.30, -0.30, -0.30, 0.30 + 0.52 * low, 0.30 + 0.52 * low};
        double[] by = {0.20, -0.20, 0.20, -0.20, 0.21 + 0.16 * low, -(0.21 + 0.16 * low)};
        double c = Math.cos(ppsi), s = Math.sin(ppsi);
        double mxX = -1e9, mnX = 1e9, mxY = -1e9, mnY = 1e9;
        for (int i = 0; i < 6; i++) {
            double wx = px + bx[i] * c - by[i] * s, wy = py + bx[i] * s + by[i] * c;
            mxX = Math.max(mxX, wx);
            mnX = Math.min(mnX, wx);
            mxY = Math.max(mxY, wy);
            mnY = Math.min(mnY, wy);
        }
        double hx = POOL_L / 2, hy = POOL_W / 2;
        double[] cl = {hx - mxX, mnX + hx, hy - mxY, mnY + hy};
        int k = 0;
        for (int i = 1; i < 4; i++) if (cl[i] < cl[k]) k = i;
        double d = cl[k];
        if (Math.abs(d) >= ANCHOR_MAX) return;
        if (k == 0) px += d;
        else if (k == 1) px -= d;
        else if (k == 2) py += d;
        else py -= d;
    }

    private float[] base(int dim, double u, double v, double r, float soc, boolean hf) {
        float[] o = new float[dim];
        o[0] = (float) u;
        o[1] = (float) v;
        o[2] = (float) r;
        o[3] = ramp;
        o[4] = rampLoad / (float) RAMP_CAP;
        o[5] = 0;
        o[6] = bin / (float) BIN_CAP;
        o[7] = soc;
        o[8] = hf ? 1 : 0;
        o[9] = prevThr;
        o[10] = prevSteer;
        o[11 + prevRamp] = 1;
        System.arraycopy(rHist, 0, o, 14, 3);
        System.arraycopy(sHist, 0, o, 17, 2);
        homeFlag = hf;
        return o;
    }

    private void world(float[] o, double x, double y, double psi, double[] wp) {
        List<double[]> bb = new ArrayList<>();
        for (double[] b : bottles) {
            double[] q = body(b[0], b[1], x, y, psi);
            bb.add(new double[]{q[0], q[1], t - b[2]});
        }
        bb.sort((a, b) -> Double.compare(Math.hypot(a[0], a[1]), Math.hypot(b[0], b[1])));
        for (int k = 0; k < Math.min(K_TARGETS, bb.size()); k++) {
            double[] q = bb.get(k);
            int j = 19 + 5 * k;
            o[j] = (float) (q[0] / 10);
            o[j + 1] = (float) (q[1] / 10);
            o[j + 2] = (float) (Math.min(Math.hypot(q[0], q[1]), 30) / 10);
            o[j + 3] = (float) (Math.min(Math.max(q[2], 0), 60) / 30);
            o[j + 4] = 1;
        }
        nearest = bb.isEmpty() ? Double.NaN : Math.hypot(bb.get(0)[0], bb.get(0)[1]);
        for (int k = 0; k < RAY_DEG.length; k++)
            o[49 + k] = (float) (ray(shore, x, y, psi + Math.toRadians(RAY_DEG[k])) / RAY_MAX);
        double[] h = body(home[0], home[1], x, y, psi);
        o[57] = (float) (h[0] / 20);
        o[58] = (float) (h[1] / 20);
        o[59] = (float) (Math.hypot(h[0], h[1]) / 20);
        double[] w = body(wp[0], wp[1], x, y, psi);
        o[60] = (float) (w[0] / 20);
        o[61] = (float) (w[1] / 20);
        o[62] = (float) (Math.hypot(w[0], w[1]) / 20);
    }

    private static float[] clip5(float[] o) {
        for (int i = 0; i < o.length; i++) o[i] = Math.max(-5f, Math.min(5f, o[i]));
        return o;
    }

    /** rl_captain._obs_pool, one tick (DT): dead reckoning from the gyro + a motor model. */
    float[] obsPool() {
        if (!poolStarted) {
            why = "pool: waiting for the Pixhawk's gyro to set the start mark";
            return null;
        }
        if (yawAt < 0 || t - yawAt > 1.0) {
            why = "pool: waiting for the Pixhawk's gyro";
            return null;
        }
        float soc = soc();
        double r = Math.toRadians(yawRate);
        ppsi = ((Math.toRadians(yawHeading - heading0)) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI);
        double batt = 0.82 + 0.18 * soc;
        double thrust = T_MAX * batt * (Math.pow(outLeft, THR_EXP) + Math.pow(outRight, THR_EXP));
        double low = Math.max(0, Math.min(1, ramp));
        double drag = XU * pu + (XUU + low * RAMP_XUU) * pu * Math.abs(pu);
        pu += (thrust - drag) / (MASS * 1.05) * DT;
        px += pu * Math.cos(ppsi) * DT;
        py += pu * Math.sin(ppsi) * DT;
        float[] g = guardInputs();
        if (g[0] > 0) pu = 0;
        catching(px, py, ppsi);
        forgetOld();
        boolean clean = caught > 0 && bottles.isEmpty() && rampLoad == 0 && t - lastSight > 8;
        boolean hf = clean || bin >= 0.8 * BIN_CAP || soc < 0.2;
        double[] wp = wps.get(wpI % wps.size());
        if (Math.hypot(px - wp[0], py - wp[1]) < POOL_WP_R) {
            wpI++;
            wp = wps.get(wpI % wps.size());
        }
        shiftR((float) r);
        float[] o = base(net().obsDim, pu, 0, r, soc, hf);
        world(o, px, py, ppsi, wp);
        o[5] = g[0];
        o[39] = g[1];
        if (o.length > 63) o[63] = 1;
        goal = hf ? "parking on the start spot" : bottles.isEmpty() ? "waiting for plastic"
                : String.format(Locale.US, "plastic %.1f m away", nearest);
        why = "pool";
        return clip5(o);
    }

    /** rl_captain._obs_outdoor: GPS + compass. */
    float[] obsOutdoor() {
        if (Float.isNaN(compassDeg)) {
            why = "waiting for the compass";
            return null;
        }
        if (gpsFix < 3 || Double.isNaN(lat)) {
            why = "waiting for GPS";
            return null;
        }
        if (Double.isNaN(lat0)) {
            lat0 = lat;
            lng0 = lng;
            cos0 = Math.cos(Math.toRadians(lat));
            home = new double[]{0, 0};
            for (int k = 0; k < 6; k++)
                wps.add(new double[]{SEARCH_RADIUS_M * Math.cos(Math.toRadians(60 * k)),
                        SEARCH_RADIUS_M * Math.sin(Math.toRadians(60 * k))});
        }
        double[] pos = ne(lat, lng);
        double psi = Math.toRadians(compassDeg);
        double n0 = t - gpsAt < 2 ? vn : 0, e0 = t - gpsAt < 2 ? ve : 0;
        double u = n0 * Math.cos(psi) + e0 * Math.sin(psi), v = -n0 * Math.sin(psi) + e0 * Math.cos(psi);
        double r = yawAt >= 0 && t - yawAt < 1.0 ? Math.toRadians(yawRate) : 0;
        float soc = soc();
        guardInputs();
        catching(pos[0], pos[1], psi);
        forgetOld();
        double[] wp = wps.get(wpI % wps.size());
        if (Math.hypot(pos[0] - wp[0], pos[1] - wp[1]) < 3.0) {
            wpI++;
            wp = wps.get(wpI % wps.size());
        }
        boolean hf = bin >= 0.8 * BIN_CAP || soc < 0.2;
        shiftR((float) r);
        float[] o = base(net().obsDim, u, v, r, soc, hf);
        world(o, pos[0], pos[1], psi, wp);
        goal = hf ? "going home" : bottles.isEmpty() ? "waiting for plastic"
                : String.format(Locale.US, "plastic %.1f m away", nearest);
        why = "river";
        return clip5(o);
    }

    private void shiftR(float r) {
        rHist[2] = rHist[1];
        rHist[1] = rHist[0];
        rHist[0] = r;
    }

    private void forgetOld() {
        bottles.removeIf(b -> t - b[2] > SEEN_FORGET_S);
    }

    /**
     * rl_captain._decide: the captain's answer -> {thr, steer (the Pixhawk's skid mix), scoop down?}.
     * guardOv = what the wall guard did on the last tick (stop / turn / go, or null), as the hub.
     */
    private float[] decide(float[] o, String guardOv, float lastFin) {
        float[] out = net().forward(o);
        float thr = Captain.throttle(out), steer = Captain.steer(out);
        int ra = Captain.ramp(out);
        float mThr = thr, mSteer = steer;
        int mRa = ra;
        if (guardOv != null) {
            mThr = 0;
            mRa = RAMP_HOLD;
            mSteer = "turn".equals(guardOv) ? (lastFin > 0 ? 1f : -1f) : 0f;
        }
        remember(mThr, mSteer, mRa);
        float left = Math.max(0, Math.min(1, thr + steer)) * THR_CAP;
        float right = Math.max(0, Math.min(1, thr - steer)) * THR_CAP;
        outThr = thr;
        outSteer = steer;
        outRamp = ra;
        outLeft = left;
        outRight = right;
        return new float[]{(left + right) / 2, (left - right) / 2, ra == RAMP_LOWER ? 1 : 0};
    }

    /** What the boat really did this tick (its memory: the scoop it believes in, the last commands). */
    private void remember(float mThr, float mSteer, int mRa) {
        float target = mRa == RAMP_LOWER ? 1f : mRa == RAMP_TIP ? -1f : 0f;
        ramp += Math.max(-1.1f * DT, Math.min(1.1f * DT, target - ramp));
        sHist[1] = sHist[0];
        sHist[0] = prevSteer;
        prevThr = mThr;
        prevSteer = mSteer;
        prevRamp = mRa;
    }

    // =================================================================== the wall guard
    final Guard guard = new Guard();

    /** captain_guard.WallGuard (its tuned defaults); the heading pilot's turn is done here. */
    static final class Guard {
        static final double BUMP_DV = 0.12, BUMP_ANY_DV = 0.18, BUMP_WIN_S = 0.12, KICK_IGNORE_S = 0.8,
                STUCK_S = 2.2, TURN_STEER = 0.25, TURN_RATE = 4.0, STOP_S = 0.7, TURN_DEG = 140,
                TURN_MAX_S = 3.0, AWAY_S = 1.2, TRIP_WINDOW_S = 60;
        static final int TRIP_N = 3;
        final ArrayDeque<double[]> imu = new ArrayDeque<>();     // (t, ax mg, ay mg)
        final ArrayDeque<double[]> steers = new ArrayDeque<>();  // (t, steer, rate)
        final ArrayDeque<Double> escapes = new ArrayDeque<>();
        String state = "idle", why = "";
        double since, target, turnDir = 1, lastDrive;
        Double driveSince;
        boolean tripped;
        int count;
        final ArrayDeque<String> events = new ArrayDeque<>();

        void reset() {
            state = "idle";
            since = 0;
            target = 0;
            turnDir = 1;
            driveSince = null;
            lastDrive = 0;
            tripped = false;
            why = "";
            escapes.clear();
            steers.clear();
            count = 0;
        }

        void feedImu(double t, float ax, float ay) {
            imu.addLast(new double[]{t, ax, ay});
            while (imu.size() > 120) imu.removeFirst();
        }

        private Double bump(double now) {
            if (driveSince == null && now - lastDrive > 1.0) return null;
            if (driveSince != null && now - driveSince < KICK_IGNORE_S) return null;
            List<double[]> recent = new ArrayList<>(), base = new ArrayList<>();
            for (double[] s : imu) (now - s[0] <= 0.3 ? recent : base).add(s);
            if (recent.size() < 2) return null;
            double mx = 0, my = 0;
            if (base.size() >= 5) {
                double[] xs = new double[base.size()], ys = new double[base.size()];
                for (int i = 0; i < xs.length; i++) {
                    xs[i] = base.get(i)[1];
                    ys[i] = base.get(i)[2];
                }
                java.util.Arrays.sort(xs);
                java.util.Arrays.sort(ys);
                mx = xs[xs.length / 2];
                my = ys[ys.length / 2];
            }
            double g = 9.81 / 1000.0;
            for (int i = 1; i < recent.size(); i++) {
                double dvx = 0, dvy = 0;
                for (int j = i; j > 0; j--) {
                    double t1 = recent.get(j)[0], t0 = recent.get(j - 1)[0];
                    if (recent.get(i)[0] - t0 > BUMP_WIN_S) break;
                    double dt = Math.max(0, Math.min(0.06, t1 - t0));
                    dvx += (recent.get(j)[1] - mx) * g * dt;
                    dvy += (recent.get(j)[2] - my) * g * dt;
                }
                if (-dvx > BUMP_DV || Math.hypot(Math.min(dvx, 0), dvy) > BUMP_ANY_DV) return dvy * 1000.0;
            }
            return null;
        }

        private String stuck(double now) {
            if (driveSince == null || now - driveSince < STUCK_S) return null;
            List<double[]> st = new ArrayList<>();
            for (double[] s : steers) if (now - s[0] <= STUCK_S) st.add(s);
            if (st.size() < 10 || st.get(0)[0] > now - STUCK_S + 0.3) return null;
            for (double[] s : st) if (Math.abs(s[1]) <= TURN_STEER) return null;
            double mr = 0;
            for (int i = Math.max(0, st.size() - 10); i < st.size(); i++) mr = Math.max(mr, Math.abs(st.get(i)[2]));
            return mr < TURN_RATE ? "trying to turn but the boat isn't turning (nose on a wall?)" : null;
        }

        /** Every drive tick: null (the captain drives) or "stop" / "turn" / "go" (the guard drives). */
        String step(double now, double thrCmd, Double heading, double rate, double steer) {
            boolean driving = thrCmd > 0.005;
            if (driving) {
                if (driveSince == null) driveSince = now;
                lastDrive = now;
                steers.addLast(new double[]{now, steer, rate});
                while (steers.size() > 120) steers.removeFirst();
            } else {
                driveSince = null;
                steers.clear();
            }
            if (tripped) return "stop";
            if ("idle".equals(state)) {
                Double side = bump(now);
                String w = null;
                if (side != null) {
                    w = "hit something (wall?)";
                    turnDir = Math.abs(side) > 60 ? (side > 0 ? -1 : 1) : -turnDir;
                } else {
                    w = stuck(now);
                    if (w != null) turnDir = -turnDir;
                }
                if (w == null) return null;
                return start(now, heading, w);
            }
            if ("stop".equals(state)) {
                if (now - since >= STOP_S) {
                    state = "turn";
                    since = now;
                }
                return "stop";
            }
            if ("turn".equals(state)) {
                if (heading == null || Math.abs(wrap180(target - heading)) < 20 || now - since > TURN_MAX_S) {
                    state = "away";
                    since = now;
                } else {
                    return "turn";
                }
            }
            if ("away".equals(state)) {
                if (now - since >= AWAY_S) {
                    state = "idle";
                    driveSince = driving ? now : null;
                    imu.clear();
                    steers.clear();
                    return null;
                }
                return "go";
            }
            return null;
        }

        private String start(double now, Double heading, String w) {
            count++;
            escapes.addLast(now);
            while (!escapes.isEmpty() && now - escapes.peekFirst() > TRIP_WINDOW_S) escapes.removeFirst();
            if (escapes.size() >= TRIP_N) {
                tripped = true;
                why = "stuck " + escapes.size() + " times in a minute (" + w + "): stopped with the scoop up. "
                        + "Move the boat away from the wall, then flip CH6 UP and DOWN again";
                events.addLast("STOPPED: " + why);
                return "stop";
            }
            why = w + ": scoop up, turning away";
            state = "stop";
            since = now;
            target = (heading == null ? 0 : heading) + turnDir * TURN_DEG;
            events.addLast(w + " - scoop up, motors off, turning " + (turnDir > 0 ? "right" : "left") + " away");
            return "stop";
        }
    }

    static double wrap180(double d) {
        return ((d + 180.0) % 360.0 + 360.0) % 360.0 - 180.0;
    }

    // =================================================================== the drive (boat_hub.BoatDrive)
    /** What to send this tick. ch[i] for CH(i+1): -1 = leave it alone, 0 = back to the radio. */
    static final class Out {
        final int[] ch = {-1, -1, -1, -1, -1, -1, -1, -1};
        String mode;                // "MANUAL" / "HOLD" to ask for, or null
        boolean any() {
            for (int v : ch) if (v >= 0) return true;
            return false;
        }
    }

    private boolean overriding, scoopOwned, holdWanted;
    private int releaseLeft;
    private double modeT = -1e9, scoopAt = -1e9, lastCmdT = -1e9;
    private Double spinSince;
    private String scoopPos = "up";
    String who = "offline", guardOv;
    float lastFin;
    int[] lastCh = new int[8];

    String who(double now) {
        if (!fcTalking) return "offline";
        if (rcCount <= 0 || now - rcAt > 2.0) return "radio_lost";
        if (rcCh6 == 0 || rcCh6 == 65535) return "radio_lost";
        if (rcCh6 <= PILOT_SWITCH_US) return "manual";
        if (!overriding && fsThr > 0 && rcCh3 > 0 && rcCh3 < fsThr) return "radio_lost";
        if (!armed) return "disarmed";
        for (String m : GPS_MODES) if (m.equals(mode)) return "gps_mission";
        if (now < laptopUntil) return "laptop";
        if (!enabled) return "captain_off";
        return "ai";
    }

    private int thrUs(double thr) {
        return (int) Math.round(rc3Trim + thr * (rc3Max - rc3Trim));
    }

    private int steerUs(double steer) {
        double span = steer >= 0 ? rc1Max - rc1Trim : rc1Trim - rc1Min;
        return (int) Math.round(rc1Trim + Math.max(-1, Math.min(1, steer)) * span);
    }

    private double motorThr(double thr, double now) {
        if (thr <= 0.005) {
            spinSince = null;
            return 0;
        }
        thr = Math.max(thr, TWIN_START);
        if (spinSince == null) spinSince = now;
        if (now - spinSince < TWIN_KICK_S) thr = Math.max(thr, TWIN_KICK);
        return Math.min(thr, TWIN_MAX);
    }

    static double scoopTravelS() {
        double span = Math.abs(scoopDownUs - scoopUpUs);
        return span / (4000.0 * Math.max(10, Math.min(100, scoopSpeedPct)) / 100.0) + 0.5;
    }

    private String scoopFull(String want, double now) {
        want = "down".equals(want) ? "down" : "up";
        if (!want.equals(scoopPos) && ("up".equals(want) || now - scoopAt >= scoopTravelS())) {
            scoopPos = want;
            scoopAt = now;
        }
        return scoopPos;
    }

    private int scoopUs(String pos) {
        return "down".equals(pos) ? scoopDownUs : scoopUpUs;
    }

    private Double heading() {
        if (pool) return yawAt >= 0 && t - yawAt < 1.0 ? yawHeading : null;
        if (!Float.isNaN(compassDeg)) return (double) compassDeg;
        return yawAt >= 0 && t - yawAt < 1.0 ? yawHeading : null;
    }

    /** 20 times a second. */
    Out tick(double now) {
        synchronized (lock) {
            t = now;
            Out out = new Out();
            String w = who(now);
            who = w;
            if ("ai".equals(w) && !session) {
                // CH6 DOWN (armed): this captain has the boat. Pool or river, from the GPS fix.
                session = true;
                boolean gps = gpsFix >= 3 && !Double.isNaN(lat);
                pool = riverNet == null || "pool".equals(place) || (!"river".equals(place) && !gps);
                resetMemory();
                guard.reset();
                scoopOwned = false;
                holdWanted = true;                       // wait in HOLD (motors off) until plastic is seen
                guardOv = null;
                spinSince = null;
                outThr = outSteer = outLeft = outRight = 0;
                outRamp = RAMP_HOLD;
                guard.events.addLast("AI captain has the boat (" + (pool ? "pool" : "river") + ")");
            }
            if (!"ai".equals(w) && session) {
                session = false;
                outThr = outSteer = outLeft = outRight = 0;
                guard.events.addLast("AI captain let go (" + w + ")");
            }
            if (!session) {
                spinSince = null;
                scoopOwned = false;
                if (releaseLeft > 0 && !"laptop".equals(w)) {
                    out.ch[0] = 0;
                    out.ch[2] = 0;
                    out.ch[4] = 0;                       // back to the FS-i6 at once
                    releaseLeft--;
                }
                overriding = false;
                why = "off (" + w + ")";
                goal = "-";
                return out;
            }
            if (pool && !poolStarted && yawAt >= 0 && now - yawAt < 1.0) startSpot();

            float[] o = pool ? obsPool() : obsOutdoor();
            boolean engaged = o != null && !bottles.isEmpty() && !guard.tripped;
            if (o != null && !engaged) {
                // waiting: motors off, the scoop up (raising it empties a full one into the bin)
                outThr = outSteer = outLeft = outRight = 0;
                outRamp = rampLoad > 0 ? RAMP_TIP : RAMP_HOLD;
                remember(0, 0, outRamp);
                if (guard.tripped) goal = "stopped: " + guard.why;
            }
            if (engaged) {
                float[] c = decide(o, guardOv, lastFin);
                lastCmdT = now;
                String scoop = scoopFull(c[2] > 0 ? "down" : "up", now);
                out.ch[4] = scoopUs(scoop);
                scoopOwned = true;
                if (!"MANUAL".equals(mode)) {
                    spinSince = null;
                    if (now - modeT > 1.5) {
                        modeT = now;
                        out.mode = "MANUAL";
                    }
                } else {
                    Double hd = heading();
                    double rate = yawAt >= 0 && now - yawAt < 1.0 ? yawRate : 0;
                    String gd = guard.step(now, c[0], hd, rate, lastFin);
                    guardOv = gd;
                    double thr, steer;
                    if (gd != null) {
                        out.ch[4] = scoopUs(scoopFull("up", now));          // scoop up at once
                        if ("turn".equals(gd) && hd != null) {
                            double s = Math.signum(wrap180(guard.target - hd));
                            thr = THR_CAP / 2;                              // one motor on: turn
                            steer = s * THR_CAP / 2;
                        } else if ("go".equals(gd) && hd != null) {
                            thr = TWIN_START;
                            steer = Math.max(-0.15, Math.min(0.15, 0.02 * wrap180(guard.target - hd)));
                        } else {
                            thr = 0;
                            steer = 0;
                        }
                        lastFin = (float) steer;
                    } else {
                        thr = c[0];
                        steer = c[1];
                        lastFin = outSteer;
                    }
                    out.ch[0] = steerUs(steer);
                    out.ch[2] = thrUs(motorThr(thr, now));
                }
                overriding = true;
                releaseLeft = 3;
                holdWanted = true;
            } else {
                spinSince = null;
                guardOv = null;
                if (scoopOwned) {
                    String wish = now - lastCmdT < 2.0 ? scoopPos : "up";
                    out.ch[0] = 0;
                    out.ch[2] = 0;
                    out.ch[4] = scoopUs(scoopFull(wish, now));
                    releaseLeft = 3;
                }
                overriding = false;
                if (holdWanted && "MANUAL".equals(mode)) {
                    holdWanted = false;
                    out.mode = "HOLD";                       // stopped = HOLD: the motors stop
                }
            }
            for (int i = 0; i < 8; i++) lastCh[i] = Math.max(0, out.ch[i]);
            return out;
        }
    }

    // =================================================================== BrainCheck (laptop tests) only
    /** Start in the pool on the start mark now (as the hub's start + start_spot). */
    void startPoolForCheck() {
        synchronized (lock) {
            session = true;
            pool = true;
            resetMemory();
            startSpot();
        }
    }

    /** The hub's watch-mode tick (rl_captain._tick, nothing sent): {obs..., thr, steer, ramp} or null. */
    float[] watchTickForCheck(double now) {
        synchronized (lock) {
            t = now;
            float[] o = pool ? obsPool() : obsOutdoor();
            if (o == null) return null;
            decide(o, null, 0);
            float[] r = java.util.Arrays.copyOf(o, o.length + 3);
            r[o.length] = outThr;
            r[o.length + 1] = outSteer;
            r[o.length + 2] = outRamp;
            return r;
        }
    }

    // =================================================================== status (screen + /captain.json)
    String statusJson() {
        synchronized (lock) {
            StringBuilder b = new StringBuilder("{");
            b.append("\"who\":\"").append(who).append('"');
            b.append(",\"session\":").append(session);
            b.append(",\"place\":\"").append(session ? (pool ? "pool" : "river") : "-").append('"');
            b.append(",\"why\":\"").append(esc(why)).append('"');
            b.append(",\"goal\":\"").append(esc(goal)).append('"');
            b.append(",\"plastic_known\":").append(bottles.size());
            b.append(",\"nearest_m\":").append(Double.isNaN(nearest) ? "null" : String.format(Locale.US, "%.2f", nearest));
            b.append(",\"caught\":").append(caught).append(",\"in_scoop\":").append(rampLoad).append(",\"bin\":").append(bin);
            b.append(",\"guard\":\"").append(guard.tripped ? "tripped" : guard.state).append('"');
            b.append(",\"wall_bumps\":").append(bumps);
            b.append(String.format(Locale.US, ",\"throttle\":%.2f,\"steer\":%.2f,\"left_pct\":%d,\"right_pct\":%d",
                    outThr, outSteer, Math.round(outLeft * 100), Math.round(outRight * 100)));
            b.append(",\"scoop\":\"").append(scoopPos).append('"');
            b.append(",\"channels\":[");
            for (int i = 0; i < 8; i++) b.append(i > 0 ? "," : "").append(lastCh[i]);
            b.append("]");
            if (session && pool && poolStarted)
                b.append(String.format(Locale.US, ",\"pool_pos\":{\"down_m\":%.2f,\"across_m\":%.2f,\"heading_deg\":%d,\"speed\":%.2f}",
                        px + POOL_L / 2, py, Math.round(Math.toDegrees(ppsi)), pu));
            b.append(",\"pool_model\":").append(poolNet == null ? "null" : "{\"iterations\":" + poolNet.trainedIterations + ",\"inputs\":" + poolNet.obsDim + "}");
            b.append(",\"river_model\":").append(riverNet == null ? "null" : "{\"iterations\":" + riverNet.trainedIterations + ",\"inputs\":" + riverNet.obsDim + "}");
            b.append("}");
            return b.toString();
        }
    }

    /** Short lines for the phone's screen. */
    String screenText() {
        synchronized (lock) {
            String place = session ? (pool ? "pool" : "river") : "-";
            return String.format(Locale.US,
                    "AI CAPTAIN (on this phone): %s%n  %s | %s%n  plastic known %d | caught %d | bin %d | wall bumps %d%s%n"
                            + "  motors L %d%% R %d%% | scoop %s",
                    session ? "HAS THE BOAT (" + place + ")" : "off - " + who, why, goal, bottles.size(), caught, bin, bumps,
                    guard.tripped ? " | STOPPED: " + guard.why : "",
                    Math.round(outLeft * 100), Math.round(outRight * 100), scoopPos);
        }
    }

    /** Things worth telling (the guard's escapes, hand-overs), oldest first. */
    List<String> takeEvents() {
        synchronized (lock) {
            List<String> l = new ArrayList<>(guard.events);
            guard.events.clear();
            return l;
        }
    }

    private static String esc(String s) {
        return s == null ? "" : s.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}
