// TEMPLATE (Record 53, Java edition) — ZiMiL Live overlay «زميل لايف».
// The owner's rule: the floating live voice lives INSIDE the ZiMiL APK
// only (no separate floating-ball app). Phase 1 (this template):
//   - a draggable floating orb (WindowManager overlay, vector-drawn
//     circle — no emoji icons) that collapses to a ball while the
//     conversation keeps going
//   - mic start/stop via the system SpeechRecognizer (ar-EG), every
//     result posted to the local server POST /api/command with
//     voice_command=true (browser/native speech-to-text CANNOT verify a
//     voiceprint, so the Record-53 self-edit voiceprint gate refuses
//     self-modifying commands from this channel by design)
//   - speaker toggle (TTS) + transcript toggle
//   - red drop zone shown ONLY while dragging; dropping the orb there
//     ends the live session
//   - Record 54 phase 2: «شاشة» launches the SYSTEM capture consent
//     (fresh approval every time — Android's own rule) then streams
//     JPEG frames to the loopback server; «＋» opens the system file
//     picker and uploads the picked file (<=20MB) to the same server.
// Battery-safe: the orb pulse runs only while listening, recognizer
// restarts back off, everything stops on destroy.
package ai.zimil.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.webkit.CookieManager;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.media.MediaPlayer;
import android.graphics.Bitmap;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.util.Base64;
import java.util.ArrayDeque;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Locale;

public class ZimilLiveOverlay extends Service {

    private static final int NOTIF_ID = 53;
    private static final String CHANNEL_ID = "zimil_live";
    private static final String BASE = "http://127.0.0.1:8080";

    private final Handler main = new Handler(Looper.getMainLooper());
    private WindowManager wm;
    private View orbView;
    private View panelView;
    private View dropView;
    private TextView statusView;
    private TextView transcriptView;
    private WindowManager.LayoutParams orbParams;
    private SpeechRecognizer recognizer;
    private TextToSpeech tts;
    // Record 65: one sequential speech queue for live replies. Server
    // neural audio (POST /api/tts -> WAV) is preferred; the device TTS
    // is only the whole-reply fallback. segGen bumps invalidate any
    // stale fetch/player so two voices can never overlap.
    private final ArrayDeque<String> segQueue = new ArrayDeque<>();
    private MediaPlayer segPlayer;
    private boolean segPlaying;
    private volatile int segGen;
    private volatile boolean segServerDown;
    private int nativeFallbackGeneration;
    private final java.util.Set<String> nativeFallbackPendingIds = new java.util.HashSet<>();
    private volatile boolean listening;
    private volatile String lastPrimedTranscript = "";
    private Runnable voicePrimerTask;
    // Record 60 (Claude live spec): orb state machine, mic RMS level,
    // the in-bar mini orb, the collapse backdrop and cached state
    // backgrounds (violet idle / magenta listening / amber speaking).
    static final int MODE_IDLE = 0;
    static final int MODE_LISTENING = 1;
    static final int MODE_THINKING = 2;
    static final int MODE_SPEAKING = 3;
    private volatile int orbMode = MODE_IDLE;
    private volatile float rmsLevel;
    private View miniOrb;
    private View backdropView;
    private GradientDrawable orbIdleBg;
    private GradientDrawable orbListenBg;
    private GradientDrawable orbSpeakBg;
    private ToneGenerator toneGen;
    public static volatile boolean running;
    private boolean speakerOn = true;
    private boolean transcriptOn = true;
    private boolean destroyed;
    private volatile int pulseGen;
    private float downX;
    private float downY;
    private int startX;
    private int startY;
    private boolean dragging;
    // Record 54 phase 2: consented screen capture (owner approves each time)
    private MediaProjection projection;
    private VirtualDisplay vDisplay;
    private ImageReader screenReader;
    private volatile long lastFrameMs;

    public static void startFromApp(Context ctx) {
        try {
            if (ctx == null) {
                return;
            }
            if (ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED) {
                return;
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(ctx)) {
                return;
            }
            Intent i = new Intent(ctx, ZimilLiveOverlay.class);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ctx.startForegroundService(i);
            } else {
                ctx.startService(i);
            }
        } catch (Exception ignored) {
        }
    }

    public static void stopFromApp(Context ctx) {
        try {
            if (ctx != null) {
                ctx.stopService(new Intent(ctx, ZimilLiveOverlay.class));
            }
        } catch (Exception ignored) {
        }
    }

    // Record 60 (Claude live spec bridge): the single entry point the
    // app uses (JS `ZimilNative.startLive()`, the bubble, the panel).
    // Live owns the microphone, so the secret-word wake service stops
    // first — two recognizers must never fight over the mic.
    public static void startLive(Context ctx) {
        if (ctx == null) {
            return;
        }
        try {
            ctx.stopService(new Intent(ctx, ZimilWakeService.class));
        } catch (Exception ignored) {
        }
        startFromApp(ctx);
    }

    public static void stopLive(Context ctx) {
        stopFromApp(ctx);
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                getResources().getDisplayMetrics());
    }

    private GradientDrawable circle(int fill, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setShape(GradientDrawable.OVAL);
        g.setColor(fill);
        if (stroke != 0) {
            g.setStroke(dp(2), stroke);
        }
        return g;
    }

    @Override
    public void onCreate() {
        running = true;
        super.onCreate();
        createChannel();
        startForegroundWithNotif();
        wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        buildViews();
        initTts();
        startListening();
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID,
                    "زميل لايف", NotificationManager.IMPORTANCE_LOW);
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) {
                nm.createNotificationChannel(ch);
            }
        }
    }

    private void startForegroundWithNotif() {
        Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        Notification n = b.setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("زميل لايف شغال")
                .setContentText("كرة عائمة داخل تطبيق ZiMiL — اسحبها لأسفل للإنهاء")
                .build();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(NOTIF_ID, n);
        }
    }

    private int overlayType() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
    }

    private void buildViews() {
        // --- drop zone (only while dragging) ---
        dropView = new View(this);
        dropView.setBackgroundColor(0xCCB91C1C);
        WindowManager.LayoutParams dropLp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT, dp(96),
                overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                PixelFormat.TRANSLUCENT);
        dropLp.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
        dropLp.y = dp(24);
        dropView.setVisibility(View.GONE);
        try {
            wm.addView(dropView, dropLp);
        } catch (Exception ignored) {
        }

        // --- orb (the collapsed ball) ---
        orbIdleBg = circle(0xFF7C3AED, 0xFFA855F7);
        orbListenBg = circle(0xFFC026D3, 0xFFF0ABFC);
        orbSpeakBg = circle(0xFFD97706, 0xFFFBBF24);
        TextView orb = new TextView(this);
        orb.setBackground(orbIdleBg);
        orb.setTextColor(Color.WHITE);
        orb.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        orb.setGravity(Gravity.CENTER);
        orb.setText("زميل");
        orbView = orb;
        orbParams = new WindowManager.LayoutParams(dp(64), dp(64), overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT);
        orbParams.gravity = Gravity.TOP | Gravity.START;
        orbParams.x = dp(16);
        orbParams.y = dp(160);
        attachDrag(orb);
        orb.setOnClickListener(v -> togglePanel());
        try {
            wm.addView(orb, orbParams);
        } catch (Exception ignored) {
        }
        // Record 60 (Claude live spec): full-screen transparent
        // backdrop BELOW the panel (added first, so the panel stays
        // on top) — tap outside collapses the conversation to the
        // ball while it keeps running underneath.
        backdropView = new View(this);
        backdropView.setBackgroundColor(Color.TRANSPARENT);
        WindowManager.LayoutParams bdLp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT, overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT);
        backdropView.setVisibility(View.GONE);
        backdropView.setOnTouchListener((v, ev) -> {
            if (ev.getAction() == MotionEvent.ACTION_DOWN) {
                togglePanel();
            }
            return true;
        });
        try {
            wm.addView(backdropView, bdLp);
        } catch (Exception ignored) {
        }
        buildPanel();
    }

    private void attachDrag(final View v) {
        v.setOnTouchListener((view, ev) -> {
            switch (ev.getAction()) {
                case MotionEvent.ACTION_DOWN:
                    downX = ev.getRawX();
                    downY = ev.getRawY();
                    startX = orbParams.x;
                    startY = orbParams.y;
                    dragging = false;
                    return true;
                case MotionEvent.ACTION_MOVE:
                    int dx = (int) (ev.getRawX() - downX);
                    int dy = (int) (ev.getRawY() - downY);
                    if (Math.abs(dx) + Math.abs(dy) > dp(8)) {
                        dragging = true;
                        if (dropView != null) {
                            dropView.setVisibility(View.VISIBLE);
                        }
                    }
                    orbParams.x = startX + dx;
                    orbParams.y = startY + dy;
                    try {
                        wm.updateViewLayout(v, orbParams);
                    } catch (Exception ignored) {
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    boolean overDrop = ev.getRawY() > getResources().getDisplayMetrics().heightPixels - dp(150);
                    if (dropView != null) {
                        dropView.setVisibility(View.GONE);
                    }
                    if (dragging && overDrop) {
                        stopSelf();
                    }
                    dragging = false;
                    return true;
                default:
                    return false;
            }
        });
    }

    private Button pill(String label, View.OnClickListener cb) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(Color.WHITE);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(999));
        g.setColor(0xFF211736);
        g.setStroke(dp(1), 0xFFA855F7);
        b.setBackground(g);
        b.setMinHeight(dp(46));
        b.setOnClickListener(cb);
        return b;
    }

    private void buildPanel() {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        // Record 60 (Claude live identity): dark glass — deep violet
        // gradient fill with a violet edge. No brand blue anywhere.
        GradientDrawable pg = new GradientDrawable(
                GradientDrawable.Orientation.BOTTOM_TOP,
                new int[]{0xE6110B22, 0xE61E1040});
        pg.setCornerRadius(dp(20));
        pg.setStroke(dp(1), 0xFFA855F7);
        panel.setBackground(pg);
        int pad = dp(12);
        panel.setPadding(pad, pad, pad, pad);

        // Record 60 (Claude live spec): speaker + transcript toggles
        // pinned at the top-start of the conversation card.
        LinearLayout topRow = new LinearLayout(this);
        topRow.setOrientation(LinearLayout.HORIZONTAL);
        topRow.setGravity(Gravity.START);
        topRow.addView(pill("🔊 المكبر", v -> {
            speakerOn = !speakerOn;
            toast(speakerOn ? "المكبر: شغال" : "المكبر: صامت");
        }));
        topRow.addView(pill("📝 النص", v -> {
            transcriptOn = !transcriptOn;
            transcriptView.setVisibility(transcriptOn ? View.VISIBLE : View.GONE);
        }));
        panel.addView(topRow);

        statusView = new TextView(this);
        statusView.setTextColor(0xFFDDD6FE);
        statusView.setText("زميل لايف جاهز — اتكلم…");
        panel.addView(statusView);

        transcriptView = new TextView(this);
        transcriptView.setTextColor(Color.WHITE);
        transcriptView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        transcriptView.setVisibility(View.VISIBLE);
        panel.addView(transcriptView);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.addView(pill("✕ إنهاء", v -> stopSelf()));
        row.addView(pill("ميك", v -> {
            if (listening) {
                stopListening();
            } else {
                startListening();
            }
        }));
        // Record 60 (Claude live spec): the animated orb lives in the
        // bottom bar between mic and screen-share; tap toggles mic,
        // and it pulses with the same state motion as the ball.
        miniOrb = new View(this);
        miniOrb.setBackground(circle(0xFF7C3AED, 0xFFE879F9));
        LinearLayout.LayoutParams moLp = new LinearLayout.LayoutParams(dp(48), dp(48));
        moLp.gravity = Gravity.CENTER_VERTICAL;
        moLp.leftMargin = dp(8);
        moLp.rightMargin = dp(8);
        miniOrb.setLayoutParams(moLp);
        miniOrb.setOnClickListener(v -> {
            if (listening) {
                stopListening();
            } else {
                startListening();
            }
        });
        row.addView(miniOrb);
        row.addView(pill("شاشة", v -> launchShare("screen")));
        row.addView(pill("＋", v -> launchShare("attach")));
        panel.addView(row);
        panelView = panel;

        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.WRAP_CONTENT, overlayType(),
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
        lp.y = dp(12);
        panel.setVisibility(View.GONE);
        try {
            wm.addView(panel, lp);
        } catch (Exception ignored) {
        }
    }

    private void togglePanel() {
        if (panelView == null) {
            return;
        }
        boolean show = panelView.getVisibility() != View.VISIBLE;
        panelView.setVisibility(show ? View.VISIBLE : View.GONE);
        if (backdropView != null) {
            backdropView.setVisibility(show ? View.VISIBLE : View.GONE);
        }
    }

    // Record 60 (Claude live spec): orb states drive colors + motion.
    // IDLE still; LISTENING breathes with the live mic RMS; THINKING
    // slow pulse; SPEAKING fast strong bounce — deliberately
    // different from listening (owner rule, Record 60).
    private void setOrbMode(final int mode) {
        orbMode = mode;
        main.post(() -> {
            try {
                if (orbView != null) {
                    if (mode == MODE_LISTENING && orbListenBg != null) {
                        orbView.setBackground(orbListenBg);
                    } else if (mode == MODE_SPEAKING && orbSpeakBg != null) {
                        orbView.setBackground(orbSpeakBg);
                    } else if (orbIdleBg != null) {
                        orbView.setBackground(orbIdleBg);
                    }
                    if (mode == MODE_IDLE) {
                        orbView.setScaleX(1f);
                        orbView.setScaleY(1f);
                    }
                }
                if (miniOrb != null && mode == MODE_IDLE) {
                    miniOrb.setScaleX(1f);
                    miniOrb.setScaleY(1f);
                }
            } catch (Exception ignored) {
            }
        });
    }

    // Record 61 (owner): short audible cues — the owner tells by ear
    // (without looking at the screen) when ZiMiL starts hearing him
    // and when he finished speaking. Short and quiet on purpose.
    private void beep(final int tone) {
        main.post(() -> {
            try {
                if (toneGen == null) {
                    toneGen = new ToneGenerator(AudioManager.STREAM_MUSIC, 35);
                }
                toneGen.startTone(tone, 120);
            } catch (Exception ignored) {
            }
        });
    }

    private void toast(String msg) {
        main.post(() -> {
            try {
                Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
            } catch (Exception ignored) {
            }
        });
    }

    private void setStatus(final String s) {
        main.post(() -> {
            if (statusView != null) {
                statusView.setText(s);
            }
        });
    }

    private void appendTranscript(final String line) {
        main.post(() -> {
            if (transcriptView == null) {
                return;
            }
            String cur = transcriptView.getText().toString();
            String next = cur.isEmpty() ? line : cur + "\n" + line;
            if (next.length() > 4000) {
                next = next.substring(next.length() - 4000);
            }
            transcriptView.setText(next);
            if (!transcriptOn) {
                transcriptView.setVisibility(View.GONE);
            }
        });
    }

    private void initTts() {
        try {
            tts = new TextToSpeech(this, status -> {
                if (status == TextToSpeech.SUCCESS && tts != null) {
                    tts.setLanguage(new Locale("ar", "EG"));
                    // Record 64: pin ONE Arabic voice for the whole
                    // session (prefer ar-EG; among candidates prefer a
                    // male-sounding name) so the spoken voice never
                    // flips between replies.
                    try {
                        android.speech.tts.Voice chosen = null;
                        boolean chosenMale = false;
                        boolean chosenEg = false;
                        for (android.speech.tts.Voice v : tts.getVoices()) {
                            java.util.Locale loc = v.getLocale();
                            if (loc == null || !"ar".equals(loc.getLanguage())) continue;
                            String nm = v.getName() == null ? "" : v.getName().toLowerCase();
                            boolean male = nm.contains("male") || nm.contains("رجل");
                            boolean eg = "EG".equalsIgnoreCase(loc.getCountry());
                            if (chosen == null || (male && !chosenMale)
                                    || (eg && male == chosenMale && !chosenEg)) {
                                chosen = v;
                                chosenMale = male;
                                chosenEg = eg;
                            }
                        }
                        if (chosen != null) tts.setVoice(chosen);
                    } catch (Exception ignored) {
                    }
                    // Record 60: the distinct speaking animation runs
                    // only while ZiMiL's voice is actually playing.
                    tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                        @Override public void onStart(String id) {
                            setOrbMode(MODE_SPEAKING);
                            pulse(true);
                        }
                        @Override public void onDone(String id) {
                            boolean fallback = id != null && id.startsWith("zimil-live-fallback-");
                            finishNativeFallback(id);
                            beep(ToneGenerator.TONE_PROP_ACK);
                            if (!fallback && orbMode == MODE_SPEAKING) {
                                setOrbMode(MODE_LISTENING);
                            }
                        }
                        @Override public void onError(String id) {
                            boolean fallback = id != null && id.startsWith("zimil-live-fallback-");
                            finishNativeFallback(id);
                            if (!fallback && orbMode == MODE_SPEAKING) {
                                setOrbMode(MODE_THINKING);
                            }
                        }
                    });
                }
            });
        } catch (Exception ignored) {
        }
    }

    private void speak(final String text) {
        if (!speakerOn || text == null || text.isEmpty()) {
            return;
        }
        // Record 65: short system phrases use the same neural-first
        // queue as live replies (one voice everywhere, no overlap).
        speakSegment(text, true);
    }

    private synchronized void startListening() {
        if (destroyed || listening) {
            return;
        }
        main.post(() -> {
            try {
                if (recognizer == null) {
                    recognizer = SpeechRecognizer.createSpeechRecognizer(this);
                    recognizer.setRecognitionListener(new RecognitionListener() {
                        @Override public void onReadyForSpeech(Bundle p) { setStatus("بسمعك…"); setOrbMode(MODE_LISTENING); pulse(true); beep(ToneGenerator.TONE_PROP_BEEP); }
                        @Override public void onBeginningOfSpeech() { }
                        @Override public void onRmsChanged(float r) {
                            // Record 60 (Claude spec): the orb follows
                            // the real mic level while listening.
                            float v = r / 10.0f;
                            if (v < 0f) { v = 0f; }
                            if (v > 1f) { v = 1f; }
                            if (v > rmsLevel) { rmsLevel = v; }
                        }
                        @Override public void onBufferReceived(byte[] b) { }
                        @Override public void onEndOfSpeech() { pulse(false); }
                        @Override public void onError(int e) {
                            pulse(false);
                            setOrbMode(MODE_IDLE);
                            listening = false;
                            main.postDelayed(ZimilLiveOverlay.this::startListening, 2000);
                        }
                        @Override public void onResults(Bundle r) {
                            listening = false;
                            pulse(false);
                            if (voicePrimerTask != null) main.removeCallbacks(voicePrimerTask);
                            lastPrimedTranscript = "";
                            ArrayList<String> m = r.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                            String text = (m != null && !m.isEmpty()) ? m.get(0) : "";
                            if (text != null && !text.trim().isEmpty()) {
                                appendTranscript("أنت: " + text.trim());
                                sendToZimil(text.trim());
                            } else {
                                main.postDelayed(ZimilLiveOverlay.this::startListening, 800);
                            }
                        }
                        @Override public void onPartialResults(Bundle p) {
                            ArrayList<String> partial = p.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                            if (partial != null && !partial.isEmpty()) primeVoicePartial(partial.get(0));
                        }
                        @Override public void onEvent(int t, Bundle b) { }
                    });
                }
                Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                        RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ar-EG");
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                recognizer.startListening(intent);
                listening = true;
            } catch (Exception e) {
                listening = false;
                toast("التعرف الصوتي مش متاح هنا — جرّب من الواجهة نفسها");
            }
        });
    }

    // Partial text only primes safe caches; final transcript remains authoritative.
    private void primeVoicePartial(String raw) {
        final String partial = raw == null ? "" : raw.trim();
        if (partial.length() < 3 || partial.equals(lastPrimedTranscript)) return;
        lastPrimedTranscript = partial;
        if (voicePrimerTask != null) main.removeCallbacks(voicePrimerTask);
        voicePrimerTask = () -> new Thread(() -> {
            HttpURLConnection conn = null;
            try {
                JSONObject payload = new JSONObject();
                payload.put("text", partial);
                conn = (HttpURLConnection) new URL(BASE + "/api/voice/primer").openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(1800);
                conn.setReadTimeout(2500);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                try {
                    String cookies = CookieManager.getInstance().getCookie(BASE);
                    if (cookies != null && !cookies.isEmpty()) conn.setRequestProperty("Cookie", cookies);
                } catch (Exception ignored) { }
                OutputStream os = conn.getOutputStream();
                os.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                os.close();
                conn.getInputStream().close();
            } catch (Exception ignored) {
                // Optimization only: never block the final command path.
            } finally {
                if (conn != null) conn.disconnect();
            }
        }, "zimil-voice-primer").start();
        main.postDelayed(voicePrimerTask, 280L);
    }

    private void stopListening() {
        listening = false;
        pulse(false);
        setOrbMode(MODE_IDLE);
        main.post(() -> {
            try {
                if (recognizer != null) {
                    recognizer.stopListening();
                }
            } catch (Exception ignored) {
            }
            setStatus("الميك مقفول — دوس «ميك» للاستمرار");
        });
    }

    private void pulse(boolean on) {
        final int gen = ++pulseGen;
        if (!on) {
            main.post(() -> {
                if (orbView != null) {
                    orbView.setScaleX(1f);
                    orbView.setScaleY(1f);
                }
                if (miniOrb != null) {
                    miniOrb.setScaleX(1f);
                    miniOrb.setScaleY(1f);
                }
            });
            return;
        }
        main.post(() -> pulseStep(gen));
    }

    private void pulseStep(int gen) {
        if (destroyed || gen != pulseGen || (!listening && orbMode == MODE_IDLE)) {
            return;
        }
        float s;
        int delay;
        if (orbMode == MODE_SPEAKING) {
            boolean hi = (System.currentTimeMillis() / 140L) % 2L == 0L;
            s = hi ? 1.20f : 1.02f;
            delay = 140;
        } else if (orbMode == MODE_THINKING) {
            boolean hi = (System.currentTimeMillis() / 320L) % 2L == 0L;
            s = hi ? 1.10f : 1.0f;
            delay = 320;
        } else {
            rmsLevel *= 0.92f;
            s = 1.05f + rmsLevel * 0.20f;
            delay = 120;
        }
        if (orbView != null) {
            orbView.setScaleX(s);
            orbView.setScaleY(s);
        }
        if (miniOrb != null) {
            miniOrb.setScaleX(s);
            miniOrb.setScaleY(s);
        }
        main.postDelayed(() -> pulseStep(gen), delay);
    }

    // Record 62 (owner): TRUE live streaming. The overlay asks the
    // command endpoint for SSE (stream:true): unified intents still
    // run server-side first (same semantics + voice gate), and plain
    // conversation streams token-by-token — each complete sentence
    // is spoken AS IT LANDS (analysis while speaking), instead of
    // waiting for the whole reply. Before this, plain speech hit a
    // commands-only endpoint and often got no reply at all.
    private void sendToZimil(final String text) {
        setStatus("بفكّر…");
        setOrbMode(MODE_THINKING);
        pulse(true);
        // Record 64/65: a new reply always silences the previous one —
        // two voices never talk over each other (device TTS and the
        // server-audio queue both stop; stale work is invalidated).
        stopAllSegs();
        new Thread(() -> {
            StringBuilder accum = new StringBuilder();
            StringBuilder unspoken = new StringBuilder();
            String finalReply = null;
            boolean firstSeg = true;
            HttpURLConnection conn = null;
            try {
                JSONObject payload = new JSONObject();
                payload.put("command", text);
                payload.put("channel", "live");
                // Native STT cannot verify a voiceprint: the server-side
                // Record-53 gate keeps self-modifying commands refused.
                payload.put("voice_command", true);
                payload.put("stream", true);
                conn = (HttpURLConnection) new URL(BASE + "/api/command").openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(120000);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("Accept", "text/event-stream");
                try {
                    String cookies = CookieManager.getInstance().getCookie(BASE);
                    if (cookies != null && !cookies.isEmpty()) {
                        conn.setRequestProperty("Cookie", cookies);
                    }
                } catch (Exception ignored) {
                }
                OutputStream os = conn.getOutputStream();
                os.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                os.close();
                int code = conn.getResponseCode();
                if (code < 200 || code >= 300) {
                    throw new Exception("http " + code);
                }
                BufferedReader br = new BufferedReader(
                        new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
                String ev = "";
                String line;
                while ((line = br.readLine()) != null) {
                    if (line.startsWith("event:")) {
                        ev = line.substring(6).trim();
                        continue;
                    }
                    if (!line.startsWith("data:")) {
                        continue;
                    }
                    String data = line.substring(5).trim();
                    if (data.isEmpty()) {
                        continue;
                    }
                    JSONObject obj = new JSONObject(data);
                    if ("delta".equals(ev)) {
                        String piece = obj.optString("text", "");
                        if (!piece.isEmpty()) {
                            accum.append(piece);
                            unspoken.append(piece);
                            int cut = lastSentenceEnd(unspoken);
                            if (cut <= 0 && unspoken.length() > 160) {
                                cut = unspoken.length();
                            }
                            if (cut > 0) {
                                speakSegment(unspoken.substring(0, cut).trim(), firstSeg);
                                firstSeg = false;
                                unspoken.delete(0, cut);
                            }
                        }
                    } else if ("done".equals(ev)) {
                        finalReply = obj.optString("reply", "");
                    } else if ("error".equals(ev)) {
                        finalReply = "";
                        break;
                    }
                    ev = "";
                }
                br.close();
            } catch (Exception ignored) {
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
            if (finalReply == null || finalReply.isEmpty()) {
                finalReply = accum.toString();
            }
            if (finalReply.isEmpty()) {
                finalReply = "ما وصلنيش رد من السيرفر المحلي — اتأكد إن ZiMiL شغال على الجهاز.";
            }
            String tail = unspoken.toString().trim();
            if (!tail.isEmpty()) {
                speakSegment(tail, firstSeg);
            }
            appendTranscript("زميل: " + finalReply);
            setStatus("بسمعك…");
            scheduleRelisten(0);
        }).start();
    }

    private void speakSegment(final String text, final boolean flush) {
        if (!speakerOn || text == null || text.trim().isEmpty()) {
            return;
        }
        if (flush) {
            stopAllSegs();
        }
        synchronized (segQueue) {
            segQueue.add(text);
        }
        pumpSegs();
    }

    // Record 65: stop EVERYTHING speech-related (native TTS queue +
    // server-audio player + pending segments) and invalidate stale
    // fetches via segGen. Called on every new reply and on destroy.
    private void stopAllSegs() {
        synchronized (segQueue) {
            segGen++;
            segQueue.clear();
            segPlaying = false;
            nativeFallbackGeneration = segGen;
            nativeFallbackPendingIds.clear();
        }
        segServerDown = false;
        main.post(() -> {
            releaseSegPlayer();
            try {
                if (tts != null) {
                    tts.stop();
                }
            } catch (Exception ignored) {
            }
        });
    }

    // Ignore callbacks from a cancelled/previous reply. A stale completion
    // must never clear the busy state of a newer speech generation.
    private void finishSeg(final int gen) {
        boolean idle;
        synchronized (segQueue) {
            if (gen != segGen) {
                return;
            }
            segPlaying = false;
            idle = segQueue.isEmpty();
        }
        if (idle) {
            main.post(() -> {
                if (gen == segGen && orbMode == MODE_SPEAKING) {
                    setOrbMode(MODE_LISTENING);
                }
            });
        }
        pumpSegs();
    }

    // Native fallback is complete only after every queued utterance
    // reports onDone/onError, not when it is merely enqueued.
    private void finishNativeFallback(final String utteranceId) {
        if (utteranceId == null) {
            return;
        }
        main.post(() -> {
            boolean finished = false;
            synchronized (segQueue) {
                if (nativeFallbackGeneration != segGen
                        || !nativeFallbackPendingIds.remove(utteranceId)) {
                    return;
                }
                if (nativeFallbackPendingIds.isEmpty()) {
                    segPlaying = false;
                    finished = true;
                }
            }
            if (finished) {
                if (orbMode == MODE_SPEAKING) {
                    setOrbMode(MODE_LISTENING);
                }
                pumpSegs();
            }
        });
    }

    private void pumpSegs() {
        synchronized (segQueue) {
            if (segPlaying || segQueue.isEmpty()) {
                return;
            }
        }
        if (segServerDown) {
            drainSegsNatively(segGen);
            return;
        }
        final String seg;
        final int gen;
        synchronized (segQueue) {
            if (segPlaying || segQueue.isEmpty()) {
                return;
            }
            segPlaying = true;
            seg = segQueue.poll();
            gen = segGen;
        }
        new Thread(() -> {
            final byte[] audio = postBytes(BASE + "/api/tts", seg);
            main.post(() -> {
                if (gen != segGen) {
                    finishSeg();
                    return;
                }
                if (audio == null || audio.length == 0) {
                    segServerDown = true;
                    synchronized (segQueue) {
                        segQueue.addFirst(seg);
                        segPlaying = false;
                    }
                    drainSegsNatively();
                    return;
                }
                playSegAudio(seg, audio, gen);
            });
        }).start();
    }

    private void playSegAudio(final String seg, final byte[] audio, final int gen) {
        try {
            File f = new File(getCacheDir(), "zimil_seg.wav");
            try (FileOutputStream fos = new FileOutputStream(f)) {
                fos.write(audio);
                fos.flush();
            }
            releaseSegPlayer();
            segPlayer = MediaPlayer.create(this, android.net.Uri.fromFile(f));
            if (segPlayer == null) {
                throw new Exception("no player");
            }
            segPlayer.setOnCompletionListener(mp -> {
                releaseSegPlayer();
                setOrbMode(MODE_LISTENING);
                finishSeg();
            });
            segPlayer.setOnErrorListener((mp, what, extra) -> {
                releaseSegPlayer();
                if (gen == segGen) {
                    segServerDown = true;
                    synchronized (segQueue) {
                        segQueue.addFirst(seg);
                        segPlaying = false;
                    }
                    drainSegsNatively();
                } else {
                    finishSeg();
                }
                return true;
            });
            setOrbMode(MODE_SPEAKING);
            pulse(true);
            segPlayer.start();
        } catch (Exception ignored) {
            releaseSegPlayer();
            if (gen == segGen) {
                segServerDown = true;
                synchronized (segQueue) {
                    segQueue.addFirst(seg);
                    segPlaying = false;
                }
                drainSegsNatively();
            } else {
                finishSeg();
            }
        }
    }

    private void releaseSegPlayer() {
        try {
            if (segPlayer != null) {
                segPlayer.release();
                segPlayer = null;
            }
        } catch (Exception ignored) {
        }
    }

    // Server voice unavailable for this reply: hand ALL remaining
    // segments to the device TTS queue, which serializes them safely
    // (no overlap, same as before Record 65 — just the fallback now).
    private void drainSegsNatively(final int gen) {
        final java.util.List<String> rest = new java.util.ArrayList<>();
        synchronized (segQueue) {
            if (gen != segGen) {
                return;
            }
            rest.addAll(segQueue);
            segQueue.clear();
        }
        if (rest.isEmpty()) {
            finishSeg(gen);
            return;
        }
        main.post(() -> {
            if (gen != segGen) {
                return;
            }
            if (!speakerOn || tts == null) {
                finishSeg(gen);
                return;
            }
            synchronized (segQueue) {
                if (gen != segGen) {
                    return;
                }
                nativeFallbackGeneration = gen;
                nativeFallbackPendingIds.clear();
                for (int i = 0; i < rest.size(); i++) {
                    nativeFallbackPendingIds.add("zimil-live-fallback-" + gen + "-" + i);
                }
                segPlaying = !nativeFallbackPendingIds.isEmpty();
            }
            for (int i = 0; i < rest.size(); i++) {
                String utteranceId = "zimil-live-fallback-" + gen + "-" + i;
                try {
                    int result = tts.speak(rest.get(i), TextToSpeech.QUEUE_ADD, null, utteranceId);
                    if (result == TextToSpeech.ERROR) {
                        finishNativeFallback(utteranceId);
                    }
                } catch (Exception ignored) {
                    finishNativeFallback(utteranceId);
                }
            }
        });
    }

    private byte[] postBytes(String urlStr, String text) {
        HttpURLConnection conn = null;
        try {
            JSONObject payload = new JSONObject();
            payload.put("text", text);
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(20000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            try {
                String ua = getSharedPreferences("zimil_native", MODE_PRIVATE)
                        .getString("web_user_agent", "");
                if (ua != null && !ua.isEmpty()) {
                    conn.setRequestProperty("User-Agent", ua);
                }
            } catch (Exception ignored) {
            }
            try {
                String cookies = CookieManager.getInstance().getCookie(BASE);
                if (cookies != null && !cookies.isEmpty()) {
                    conn.setRequestProperty("Cookie", cookies);
                }
            } catch (Exception ignored) {
            }
            try (OutputStream os = conn.getOutputStream()) {
                os.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                os.flush();
            }
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                return null;
            }
            try (InputStream in = conn.getInputStream();
                 ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
                byte[] buf = new byte[8192];
                int n;
                int total = 0;
                while ((n = in.read(buf)) != -1) {
                    total += n;
                    if (total > 8 * 1024 * 1024) {
                        return null;
                    }
                    baos.write(buf, 0, n);
                }
                return baos.toByteArray();
            }
        } catch (Exception ignored) {
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    // Record 65: don't reopen the mic while ZiMiL is still speaking
    // the tail of the reply (the recognizer would hear his own voice).
    private void scheduleRelisten(final int tries) {
        if (destroyed) {
            return;
        }
        boolean busy;
        synchronized (segQueue) {
            busy = segPlaying || !segQueue.isEmpty();
        }
        if (busy) {
            main.postDelayed(() -> scheduleRelisten(tries + 1), 700);
            return;
        }
        main.postDelayed(() -> {
            if (!destroyed) {
                startListening();
            }
        }, tries == 0 ? 600 : 0);
    }

    private int lastSentenceEnd(StringBuilder b) {
        for (int i = b.length() - 1; i >= 0; i--) {
            char c = b.charAt(i);
            if (c == '.' || c == '!' || c == '؟' || c == '?' || c == '\n' || c == '…') {
                return i + 1;
            }
        }
        return 0;
    }

    private JSONObject postJson(String urlStr, JSONObject payload) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(8000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            try {
                String ua = getSharedPreferences("zimil_native", MODE_PRIVATE)
                        .getString("web_user_agent", "");
                if (ua != null && !ua.isEmpty()) {
                    conn.setRequestProperty("User-Agent", ua);
                }
            } catch (Exception ignored) {
            }
            try {
                String cookies = CookieManager.getInstance().getCookie(BASE);
                if (cookies != null && !cookies.isEmpty()) {
                    conn.setRequestProperty("Cookie", cookies);
                }
            } catch (Exception ignored) {
            }
            OutputStream os = conn.getOutputStream();
            os.write(payload.toString().getBytes(StandardCharsets.UTF_8));
            os.close();
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                return null;
            }
            BufferedReader br = new BufferedReader(
                    new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
            br.close();
            return new JSONObject(sb.toString());
        } catch (Exception ignored) {
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        try {
            if (intent != null && "screen".equals(intent.getStringExtra("mode"))) {
                int rc = intent.getIntExtra("result_code", 0);
                Intent data = intent.getParcelableExtra("data");
                if (data != null) {
                    startScreenShare(rc, data);
                }
            }
        } catch (Exception ignored) {
        }
        return START_STICKY;
    }

    private void launchShare(String mode) {
        try {
            Intent i = new Intent(this, ZimilShareActivity.class);
            i.putExtra("mode", mode);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            toast("ما قدرتش أفتح — جرّب تاني");
        }
    }

    private void startScreenShare(int resultCode, Intent data) {
        main.post(() -> {
            try {
                MediaProjectionManager mpm = (MediaProjectionManager)
                        getSystemService(MEDIA_PROJECTION_SERVICE);
                projection = mpm.getMediaProjection(resultCode, data);
                final int w = 720;
                final int h = 1280;
                screenReader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 2);
                screenReader.setOnImageAvailableListener(r -> {
                    Image img = null;
                    try {
                        img = r.acquireLatestImage();
                        if (img == null) {
                            return;
                        }
                        long now = System.currentTimeMillis();
                        if (now - lastFrameMs < 2500) {
                            return;
                        }
                        lastFrameMs = now;
                        Image.Plane plane = img.getPlanes()[0];
                        Bitmap bmp = Bitmap.createBitmap(img.getWidth(), img.getHeight(),
                                Bitmap.Config.ARGB_8888);
                        bmp.copyPixelsFromBuffer(plane.getBuffer());
                        ByteArrayOutputStream baos = new ByteArrayOutputStream();
                        bmp.compress(Bitmap.CompressFormat.JPEG, 70, baos);
                        final String b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP);
                        new Thread(() -> {
                            JSONObject pl = new JSONObject();
                            try {
                                pl.put("image_b64", b64);
                            } catch (Exception ignored) {
                            }
                            JSONObject resp = postJson(BASE + "/api/screen/frame", pl);
                            boolean ok = resp != null && resp.optBoolean("ok");
                            setStatus(ok ? "الشاشة بتتبعت لزميل…" : "تعذّر إرسال لقطة الشاشة");
                        }).start();
                    } catch (Exception ignored) {
                    } finally {
                        if (img != null) {
                            img.close();
                        }
                    }
                }, main);
                vDisplay = projection.createVirtualDisplay("zimil-live-screen", w, h, 160,
                        DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                        screenReader.getSurface(), null, main);
                setStatus("مشاركة الشاشة شغالة — لقطات بتتبعت لزميل");
                appendTranscript("زميل: مشاركة الشاشة بدأت — اسحب الكرة لأسفل للإنهاء.");
            } catch (Exception e) {
                toast("مشاركة الشاشة ما بدأتش — جرّب تاني ووافق على طلب النظام");
            }
        });
    }

    private void stopScreenShare() {
        try {
            if (vDisplay != null) {
                vDisplay.release();
                vDisplay = null;
            }
            if (screenReader != null) {
                screenReader.close();
                screenReader = null;
            }
            if (projection != null) {
                projection.stop();
                projection = null;
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onDestroy() {
        running = false;
        try {
            if (toneGen != null) {
                toneGen.release();
                toneGen = null;
            }
        } catch (Exception ignored) {
        }
        destroyed = true;
        stopAllSegs();
        stopScreenShare();
        pulseGen++;
        try {
            if (recognizer != null) {
                recognizer.destroy();
            }
        } catch (Exception ignored) {
        }
        try {
            if (tts != null) {
                tts.stop();
                tts.shutdown();
            }
        } catch (Exception ignored) {
        }
        if (wm != null) {
            for (View v : new View[]{orbView, panelView, dropView}) {
                try {
                    if (v != null && v.isAttachedToWindow()) {
                        wm.removeView(v);
                    }
                } catch (Exception ignored) {
                }
            }
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
