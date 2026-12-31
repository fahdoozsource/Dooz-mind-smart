// TEMPLATE (Record 32f) — ZiMiL Floating Bubble (الكرة العائمة), Java edition.
// The generated Capacitor project has no Kotlin plugin, so the bubble is
// written in Java to guarantee it compiles into the APK.
// A draggable ZiMiL-identity bubble; tap expands a quick-action panel:
// live voice chat / camera+video / live screen / stop / hide.
// UI actions are queued on the local server (POST /api/bubble/action,
// loopback-only) and consumed by the owner UI, which opens the matching
// live mode. Own design (sky identity) — not a copy of any other assistant.
// Enable: open the «كرة زميل العائمة» drawer icon (ZimilBubbleShortcutActivity
// handles the overlay permission on first run).
package ai.zimil.app;

import android.Manifest;
import android.app.Service;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.Intent;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public class ZimilBubbleService extends Service {

    private WindowManager wm;
    private LinearLayout root;
    private LinearLayout panel;
    private TextView wakeRow;
    private WindowManager.LayoutParams params;
    private boolean expanded = false;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (root != null) {
            return START_STICKY;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        wm = (WindowManager) getSystemService(Context.WINDOW_SERVICE);

        GradientDrawable sky = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xFF339EC9, 0xFF247FA5});
        sky.setShape(GradientDrawable.OVAL);
        sky.setStroke(dp(1), 0x66FFFFFF);

        TextView bubble = new TextView(this);
        bubble.setText("ز");
        bubble.setTextSize(24f);
        bubble.setTextColor(0xFFFFFFFF);
        bubble.setGravity(Gravity.CENTER);
        bubble.setBackground(sky);
        bubble.setLayoutParams(new LinearLayout.LayoutParams(dp(58), dp(58)));
        bubble.setElevation(dp(6));

        panel = buildPanel();
        panel.setVisibility(View.GONE);

        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.addView(bubble);
        root.addView(panel);

        int type = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        params = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                type,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.START;
        params.x = dp(16);
        params.y = dp(140);
        attachDrag(bubble);
        try {
            wm.addView(root, params);
        } catch (Exception e) {
            Toast.makeText(this, "تعذر إظهار الكرة العائمة", Toast.LENGTH_SHORT).show();
            stopSelf();
        }
        return START_STICKY;
    }

    private TextView actionRow(String label, final Runnable onClick) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextSize(15f);
        tv.setTextColor(0xFFF0F9FF);
        tv.setPadding(dp(14), dp(10), dp(14), dp(10));
        tv.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                onClick.run();
            }
        });
        return tv;
    }

    private LinearLayout buildPanel() {
        GradientDrawable card = new GradientDrawable();
        card.setShape(GradientDrawable.RECTANGLE);
        card.setCornerRadius(dp(18));
        card.setColor(0xF008131D);
        card.setStroke(dp(1), 0xFF339EC9);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(card);
        box.setElevation(dp(8));
        TextView head = new TextView(this);
        head.setText("زميل معاك 🫧");
        head.setTextSize(14f);
        head.setTextColor(0xFF7DD3FC);
        head.setPadding(dp(14), dp(10), dp(14), dp(6));
        box.addView(head);
        box.addView(actionRow("🎙️ محادثة صوتية حية", new Runnable() {
            @Override public void run() {
                // Record 60: start the native live overlay directly —
                // the conversation ball appears over any app at once.
                try { ZimilLiveOverlay.startLive(ZimilBubbleService.this); } catch (Exception ignored) { }
                act("live", true);
            }
        }));
        box.addView(actionRow("📷 كاميرا وفيديو", new Runnable() {
            @Override public void run() { act("camera", true); }
        }));
        box.addView(actionRow("🖥️ شاشة مباشرة لزميل", new Runnable() {
            @Override public void run() { act("screen", true); }
        }));
        wakeRow = actionRow(wakeLabel(), new Runnable() {
            @Override public void run() { toggleWake(); }
        });
        box.addView(wakeRow);
        box.addView(actionRow("📱 افتح زميل (تحكم كامل)", new Runnable() {
            @Override public void run() { openApp(); }
        }));
        box.addView(actionRow("⏹ إيقاف الشغل الحالي", new Runnable() {
            @Override public void run() { act("stop", false); }
        }));
        box.addView(actionRow("✖ إخفاء الكرة", new Runnable() {
            @Override public void run() { shutdown(); }
        }));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                dp(210), LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        box.setLayoutParams(lp);
        return box;
    }

    private void togglePanel() {
        expanded = !expanded;
        if (expanded) {
            refreshWakeRow();
        }
        panel.setVisibility(expanded ? View.VISIBLE : View.GONE);
        try {
            wm.updateViewLayout(root, params);
        } catch (Exception ignored) {
        }
    }

    private void attachDrag(View v) {
        v.setOnTouchListener(new View.OnTouchListener() {
            private int downX;
            private int downY;
            private int startX;
            private int startY;
            private boolean moved;

            @Override
            public boolean onTouch(View view, MotionEvent ev) {
                switch (ev.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        downX = (int) ev.getRawX();
                        downY = (int) ev.getRawY();
                        startX = params.x;
                        startY = params.y;
                        moved = false;
                        return true;
                    case MotionEvent.ACTION_MOVE: {
                        int dx = (int) ev.getRawX() - downX;
                        int dy = (int) ev.getRawY() - downY;
                        if (Math.abs(dx) > dp(8) || Math.abs(dy) > dp(8)) {
                            moved = true;
                        }
                        params.x = startX + dx;
                        params.y = startY + dy;
                        try {
                            wm.updateViewLayout(root, params);
                        } catch (Exception ignored) {
                        }
                        return true;
                    }
                    case MotionEvent.ACTION_UP:
                        if (!moved) {
                            togglePanel();
                        }
                        return true;
                    default:
                        return false;
                }
            }
        });
    }

    private void act(final String action, final boolean launch) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                HttpURLConnection conn = null;
                try {
                    conn = (HttpURLConnection) new URL("http://127.0.0.1:8080/api/bubble/action").openConnection();
                    conn.setRequestMethod("POST");
                    conn.setConnectTimeout(4000);
                    conn.setReadTimeout(4000);
                    conn.setDoOutput(true);
                    conn.setRequestProperty("Content-Type", "application/json");
                    byte[] payload = new JSONObject().put("action", action)
                            .toString().getBytes(StandardCharsets.UTF_8);
                    OutputStream os = conn.getOutputStream();
                    os.write(payload);
                    os.close();
                    conn.getResponseCode();
                } catch (Exception ignored) {
                } finally {
                    if (conn != null) {
                        conn.disconnect();
                    }
                }
            }
        }).start();
        if (launch) {
            openApp();
        } else if ("stop".equals(action)) {
            Toast.makeText(this, "⏹ اتبعت أمر الإيقاف لزميل", Toast.LENGTH_SHORT).show();
        }
    }

    private boolean wakeEnabled() {
        try {
            return getSharedPreferences("zimil_prefs", Context.MODE_PRIVATE)
                    .getBoolean("wake_enabled", false);
        } catch (Exception ignored) {
            return false;
        }
    }

    private String wakeLabel() {
        return wakeEnabled() ? "👂 الاستماع لندائي: شغّال ✅" : "👂 الاستماع لندائي: مقفل";
    }

    private void refreshWakeRow() {
        if (wakeRow != null) {
            wakeRow.setText(wakeLabel());
        }
    }

    private void toggleWake() {
        if (wakeEnabled()) {
            try {
                stopService(new Intent(this, ZimilWakeService.class));
            } catch (Exception ignored) {
            }
            getSharedPreferences("zimil_prefs", Context.MODE_PRIVATE)
                    .edit().putBoolean("wake_enabled", false).apply();
            refreshWakeRow();
            Toast.makeText(this, "👂 الاستماع للنداء اتقفل", Toast.LENGTH_SHORT).show();
            return;
        }
        boolean mic = Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                        == PackageManager.PERMISSION_GRANTED;
        if (!mic) {
            Toast.makeText(this,
                    "فعّل الميكروفون الأول من زر «الاستماع لندائي» في واجهة زميل، وبعدين ارجع للكرة",
                    Toast.LENGTH_LONG).show();
            openApp();
            return;
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(new Intent(this, ZimilWakeService.class));
            } else {
                startService(new Intent(this, ZimilWakeService.class));
            }
            Toast.makeText(this,
                    "👂 سامعك دلوقتي — قول «بقولك يا زميل» في أي وقت",
                    Toast.LENGTH_SHORT).show();
        } catch (Exception ignored) {
            Toast.makeText(this, "تعذر تشغيل الاستماع", Toast.LENGTH_SHORT).show();
        }
        refreshWakeRow();
    }

    private void openApp() {
        try {
            Intent i = getPackageManager().getLaunchIntentForPackage(getPackageName());
            if (i != null) {
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
                startActivity(i);
            }
        } catch (Exception ignored) {
        }
    }

    private void shutdown() {
        try {
            if (root != null && wm != null) {
                wm.removeView(root);
            }
        } catch (Exception ignored) {
        }
        root = null;
        stopSelf();
    }

    @Override
    public void onDestroy() {
        try {
            if (root != null && wm != null) {
                wm.removeView(root);
            }
        } catch (Exception ignored) {
        }
        root = null;
        super.onDestroy();
    }
}
