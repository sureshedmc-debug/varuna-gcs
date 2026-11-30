package ai.varuna.boatlink;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/**
 * One screen. Boat Link 5.0: the phone sits on the boat, plugged into the Pixhawk's
 * USB (OTG). It gives the Pixhawk its GPS, passes the Pixhawk's MAVLink to the laptop
 * and sends the camera - and its own AI captain collects plastic with no laptop at all
 * (arm with the FS-i6 + CH6 DOWN). The Pixhawk drives the boat; the FS-i6 always wins.
 */
public class MainActivity extends Activity {
    private TextView status, headline;
    private Button captainBtn, placeBtn, testBtn;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(32, 24, 32, 24);
        root.setBackgroundColor(Color.rgb(10, 22, 34));

        headline = new TextView(this);
        headline.setTextSize(22);
        headline.setTypeface(Typeface.DEFAULT_BOLD);
        headline.setTextColor(Color.WHITE);
        root.addView(headline);

        TextView sub = new TextView(this);
        sub.setText("Plug the Pixhawk into this phone (USB OTG). The phone gives the Pixhawk its GPS, "
                + "links it to the laptop and sends the camera. AI captain: arm with the FS-i6, flip CH6 DOWN - "
                + "it waits, and goes for plastic when the camera sees it. CH6 UP = you drive, at once.");
        sub.setTextSize(14);
        sub.setTextColor(Color.rgb(150, 170, 190));
        sub.setPadding(0, 6, 0, 10);
        root.addView(sub);

        LinearLayout buttons = new LinearLayout(this);
        buttons.setOrientation(LinearLayout.HORIZONTAL);
        buttons.setGravity(Gravity.START);
        Button battery = new Button(this);
        battery.setText("Let it run in the background");
        battery.setOnClickListener(v -> askBattery());
        buttons.addView(battery);
        Button stop = new Button(this);
        stop.setText("Stop");
        stop.setOnClickListener(v -> {
            stopService(new Intent(this, LinkService.class));
            finish();
        });
        buttons.addView(stop);
        root.addView(buttons);

        LinearLayout cap = new LinearLayout(this);
        cap.setOrientation(LinearLayout.HORIZONTAL);
        captainBtn = new Button(this);
        captainBtn.setOnClickListener(v -> {
            LinkService s = LinkService.instance;
            if (s != null && s.brain != null) s.setCaptainEnabled(!s.brain.enabled);
            refreshButtons();
        });
        cap.addView(captainBtn);
        placeBtn = new Button(this);
        placeBtn.setOnClickListener(v -> {
            LinkService s = LinkService.instance;
            if (s == null || s.brain == null) return;
            String p = s.brain.place;
            s.setCaptainPlace("pool".equals(p) ? "river" : "river".equals(p) ? "auto" : "pool");
            refreshButtons();
        });
        cap.addView(placeBtn);
        testBtn = new Button(this);
        testBtn.setText("Test camera AI");
        testBtn.setOnClickListener(v -> {
            LinkService s = LinkService.instance;
            if (s != null) s.previewUntil = android.os.SystemClock.elapsedRealtime() + 30000;
        });
        cap.addView(testBtn);
        root.addView(cap);

        status = new TextView(this);
        status.setTextSize(14);
        status.setTextColor(Color.rgb(220, 232, 240));
        status.setTypeface(Typeface.MONOSPACE);
        status.setPadding(0, 16, 0, 0);
        ScrollView sv = new ScrollView(this);
        sv.addView(status);
        root.addView(sv);
        setContentView(root);

        askPermissions();
    }

    private boolean has(String p) {
        return checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED;
    }

    private void askPermissions() {
        List<String> want = new ArrayList<>();
        want.add(Manifest.permission.ACCESS_FINE_LOCATION);
        want.add(Manifest.permission.ACCESS_COARSE_LOCATION);
        want.add(Manifest.permission.CAMERA);
        if (Build.VERSION.SDK_INT >= 33) want.add(Manifest.permission.POST_NOTIFICATIONS);
        List<String> missing = new ArrayList<>();
        for (String p : want) if (!has(p)) missing.add(p);
        if (missing.isEmpty()) startLink();
        else requestPermissions(missing.toArray(new String[0]), 1);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        startLink();                                    // runs with whatever was allowed
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        startLink();                                    // Pixhawk plugged in: make sure the link runs
    }

    private void startLink() {
        Intent i = new Intent(this, LinkService.class);
        try {
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
        } catch (Exception ignored) {
        }
    }

    private void askBattery() {
        try {
            startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        ui.post(refresh);
    }

    @Override
    protected void onPause() {
        super.onPause();
        ui.removeCallbacks(refresh);
    }

    private void refreshButtons() {
        LinkService s = LinkService.instance;
        BoatBrain b = s == null ? null : s.brain;
        captainBtn.setEnabled(b != null);
        placeBtn.setEnabled(b != null && !b.session);
        captainBtn.setText(b == null ? "AI captain: loading" : b.enabled ? "AI captain: ON" : "AI captain: OFF");
        placeBtn.setText(b == null ? "Place: -" : "Place: " + b.place.toUpperCase(java.util.Locale.US));
    }

    private final Runnable refresh = new Runnable() {
        @Override
        public void run() {
            LinkService s = LinkService.instance;
            if (!has(Manifest.permission.ACCESS_FINE_LOCATION)) {
                headline.setText("Location not allowed: the Pixhawk needs the phone's GPS. Allow it in Settings");
                headline.setTextColor(Color.rgb(255, 120, 100));
                status.setText(s == null ? "" : s.statusText());
            } else if (s == null) {
                headline.setText("Starting...");
                headline.setTextColor(Color.YELLOW);
                status.setText("");
            } else if (!s.pixhawkTalking()) {
                headline.setText("Waiting for the Pixhawk (USB)");
                headline.setTextColor(Color.YELLOW);
                status.setText(s.statusText());
            } else if (s.brain != null && s.brain.session) {
                headline.setText("AI CAPTAIN HAS THE BOAT (CH6 UP = you)");
                headline.setTextColor(Color.rgb(90, 220, 120));
                status.setText(s.statusText());
            } else if (s.laptopCount() == 0) {
                headline.setText(s.brain != null && s.brain.enabled ? "Pixhawk OK - AI captain ready (no laptop needed)"
                        : "Pixhawk OK - waiting for the laptop");
                headline.setTextColor(Color.YELLOW);
                status.setText(s.statusText());
            } else {
                headline.setText("LINKED: Pixhawk + laptop   " + s.whoDrives());
                headline.setTextColor(Color.rgb(90, 220, 120));
                status.setText(s.statusText());
            }
            refreshButtons();
            ui.postDelayed(this, 1000);
        }
    };
}
