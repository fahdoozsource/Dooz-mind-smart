// TEMPLATE (Record 32g, Java edition) — ZiMiL Wake Service «النداء الصوتي».
// Hands-free voice wake: a microphone foreground service that listens for
// the owner calling ZiMiL by voice («بقولك يازميل» فقط) —
// without touching anything. Every transcript goes to the configured ZiMiL server
// (POST /api/wake/check), which is the single source of truth: casual
// friend-talk («إنت فين يا زميلي») stays completely silent. On a real wake:
// ZiMiL speaks an acknowledgment, posts a "live" bubble action so the UI
// opens the live voice conversation, and launches the app.
// Voiceprint gate: after a wake phrase is heard, the service records
// a short clip and asks the configured ZiMiL server to compare it with
// an enrolled voiceprint. Only "owner" or "user" decisions proceed;
// "not_owner" and "unavailable" both fail closed.
// The generated Capacitor project has no Kotlin plugin, so this is Java.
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
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.speech.RecognizerIntent;
import android.speech.RecognitionListener;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.util.Base64;
import android.widget.Toast;
import android.webkit.CookieManager;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Locale;

public class ZimilWakeService extends Service {

    private static final int NOTIF_ID = 32;
    private static final String CHANNEL_ID = "zimil_wake";
    private static final String PREFS = "zimil_prefs";
    private static final String KEY_WAKE = "wake_enabled";
    private static final String BASE_URL = "http://127.0.0.1:8080";
    private static final long TRIGGER_COOLDOWN_MS = 8000L;
    private static final long RESUME_AFTER_ACK_MS = 4500L;

    private final Handler main = new Handler(Looper.getMainLooper());
    private SpeechRecognizer recognizer;
    private TextToSpeech tts;
    private boolean running = false;
    private boolean pausedForAck = false;
    private long lastTriggerAt = 0L;
    private String lastCheckedText = "";
    private long lastCheckedAt = 0L;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    /** Record 51 (owner): NO-BUTTON autostart — the secret-word wake
     *  («بقولك يازميل») begins listening by itself whenever
     *  the app opens or the user explicitly starts the bubble, as long as
     *  microphone permission and on-device speech recognition are available.
     *  The app must be opened again after a device reboot; background boot
     *  broadcasts cannot reliably start a microphone foreground service. */
    public static void startFromApp(Context ctx) {
        try {
            if (ctx == null) {
                return;
            }
            if (ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED) {
                return;
            }
            Intent i = new Intent(ctx, ZimilWakeService.class);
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
                ctx.stopService(new Intent(ctx, ZimilWakeService.class));
            }
        } catch (Exception ignored) {
        }
    }

    private boolean hasMicPermission() {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                        == PackageManager.PERMISSION_GRANTED;
    }

    private void setWakePref(boolean on) {
        try {
            getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                    .edit().putBoolean(KEY_WAKE, on).apply();
        } catch (Exception ignored) {
        }
    }

    private Notification buildNotification() {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID, "الاستماع للنداء الصوتي", NotificationManager.IMPORTANCE_LOW);
            ch.setDescription("زميل بيسمع كلمتك السرية «بقولك يازميل»");
            if (nm != null) {
                nm.createNotificationChannel(ch);
            }
            builder = new Notification.Builder(this, CHANNEL_ID);
        } else {
            builder = new Notification.Builder(this);
        }
        return builder
                .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                .setContentTitle("زميل سامعك 👂")
                .setContentText("قول «بقولك يا زميل» في أي وقت — سامعك من غير ما تدوس حاجة")
                .setContentIntent(null)
                .build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!hasMicPermission()) {
            setWakePref(false);
            stopSelf();
            return START_NOT_STICKY;
        }
        Notification notif = buildNotification();
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(NOTIF_ID, notif);
            }
        } catch (Exception ignored) {
            try {
                startForeground(NOTIF_ID, notif);
            } catch (Exception ignored2) {
                stopSelf();
                return START_NOT_STICKY;
            }
        }
        setWakePref(true);
        if (!running) {
            running = true;
            if (!initRecognizer()) {
                running = false;
                setWakePref(false);
                stopForeground(true);
                stopSelf();
                return START_NOT_STICKY;
            }
            initTts();
            startListening();
        }
        return START_STICKY;
    }

    private void initTts() {
        try {
            tts = new TextToSpeech(this, new TextToSpeech.OnInitListener() {
                @Override
                public void onInit(int status) {
                    if (status != TextToSpeech.SUCCESS || tts == null) {
                        return;
                    }
                    Locale arEg = new Locale("ar", "EG");
                    int res = tts.setLanguage(arEg);
                    if (res == TextToSpeech.LANG_MISSING_DATA
                            || res == TextToSpeech.LANG_NOT_SUPPORTED) {
                        tts.setLanguage(new Locale("ar"));
                    }
                }
            });
        } catch (Exception ignored) {
            tts = null;
        }
    }

    private boolean initRecognizer() {
        // Privacy invariant: never fall back to the generic recognizer,
        // which may route microphone audio to a network speech service.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S
                || !SpeechRecognizer.isOnDeviceRecognitionAvailable(this)) {
            recognizer = null;
            return false;
        }
        try {
            recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(this);
            if (recognizer == null) {
                return false;
            }
            recognizer.setRecognitionListener(new RecognitionListener() {
                @Override public void onReadyForSpeech(Bundle params) { }
                @Override public void onBeginningOfSpeech() { }
                @Override public void onRmsChanged(float rmsdB) { }
                @Override public void onBufferReceived(byte[] buffer) { }
                @Override public void onEndOfSpeech() { }

                @Override
                public void onError(int error) {
                    scheduleRestart(600L);
                }

                @Override
                public void onResults(Bundle results) {
                    String text = firstResult(results);
                    if (text != null && !text.trim().isEmpty()) {
                        checkWake(text.trim());
                    }
                    scheduleRestart(300L);
                }

                @Override
                public void onPartialResults(Bundle partialResults) {
                    String text = firstResult(partialResults);
                    if (text != null && !text.trim().isEmpty()) {
                        checkWake(text.trim());
                    }
                }

                @Override
                public void onEvent(int eventType, Bundle params) { }
            });
            return true;
        } catch (Exception ignored) {
            recognizer = null;
            return false;
        }
    }

    private String firstResult(Bundle results) {
        try {
            ArrayList<String> list = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            if (list != null && !list.isEmpty()) {
                return list.get(0);
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    private void startListening() {
        if (!running || pausedForAck || recognizer == null) {
            return;
        }
        try {
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                    RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ar-EG");
            i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
            recognizer.startListening(i);
        } catch (Exception exc) {
            scheduleRestart(900L);
        }
    }

    private void scheduleRestart(long delayMs) {
        if (!running || pausedForAck) {
            return;
        }
        main.postDelayed(new Runnable() {
            @Override
            public void run() {
                startListening();
            }
        }, delayMs);
    }

    private void checkWake(final String text) {
        long now = System.currentTimeMillis();
        if (now - lastTriggerAt < TRIGGER_COOLDOWN_MS) {
            return;
        }
        if (text.equals(lastCheckedText) && now - lastCheckedAt < 3000L) {
            return;
        }
        lastCheckedText = text;
        lastCheckedAt = now;
        new Thread(new Runnable() {
            @Override
            public void run() {
                JSONObject resp = postJson(BASE_URL + "/api/wake/check",
                        jsonPair("text", text));
                if (resp == null || !resp.optBoolean("should_reply", false)) {
                    return; // silent — casual talk or no wake phrase
                }
                lastTriggerAt = System.currentTimeMillis();
                final String ack = resp.optString("ack_reply", "معاك، قولي عايز إيه؟");
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        onWakeDetected(ack);
                    }
                });
            }
        }).start();
    }

    private void onWakeDetected(final String ack) {
        // Pause listening while ZiMiL speaks so he doesn't hear himself.
        pausedForAck = true;
        try {
            if (recognizer != null) {
                recognizer.cancel();
            }
        } catch (Exception ignored) {
        }
        // Record 32h: voiceprint gate before anything else happens.
        recordClipThenVerify(ack);
    }

    private void proceedWake(final String ack) {
        speak(ack);
        postBubbleLive();
        openApp();
        Toast.makeText(this, "👂 سمعتك! زميل معاك…", Toast.LENGTH_SHORT).show();
        // Record 61 (owner): calling ZiMiL from afar starts the LIVE
        // conversation itself — the ball appears over the current app
        // and owns the microphone (startLive stops this wake service;
        // wake listening resumes after the app is opened again). The ball
        // exists ONLY for the live session: ending it (✕ button /
        // drag to the red zone / stop) removes it completely, and it
        // never autostarts on app open or boot.
        try { ZimilLiveOverlay.startLive(this); } catch (Exception ignored) { }
    }

    private void recordClipThenVerify(final String ack) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                String decision = "unavailable";
                MediaRecorder recorder = null;
                File clip = new File(getCacheDir(), "zimil_wake_clip.m4a");
                byte[] audioBytes = null;
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                        recorder = new MediaRecorder(ZimilWakeService.this);
                    } else {
                        recorder = new MediaRecorder();
                    }
                    recorder.setAudioSource(MediaRecorder.AudioSource.MIC);
                    recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
                    recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
                    recorder.setOutputFile(clip.getAbsolutePath());
                    recorder.prepare();
                    recorder.start();
                    try {
                        Thread.sleep(3000L);
                    } catch (InterruptedException ignored) {
                    }
                    try {
                        recorder.stop();
                    } catch (Exception ignored) {
                    }
                    recorder.release();
                    recorder = null;
                    audioBytes = readAll(clip);
                    if (audioBytes != null && audioBytes.length > 0) {
                        String b64 = Base64.encodeToString(audioBytes, Base64.NO_WRAP);
                        JSONObject resp = postJson(
                                BASE_URL + "/api/wake/verify-voice",
                                jsonPair("audio_b64", b64));
                        java.util.Arrays.fill(audioBytes, (byte) 0);
                        audioBytes = null;
                        if (resp != null) {
                            String verifiedDecision = resp.optString("decision", "");
                            if ("owner".equals(verifiedDecision) || "user".equals(verifiedDecision)) {
                                decision = "proceed";
                            } else if ("not_owner".equals(verifiedDecision)) {
                                decision = "not_owner";
                            }
                        }
                    }
                } catch (Exception ignored) {
                    decision = "unavailable"; // fail closed: no voice proof, no wake action
                } finally {
                    try {
                        if (recorder != null) {
                            recorder.release();
                        }
                    } catch (Exception ignored) {
                    }
                    try {
                        if (clip.exists()) {
                            clip.delete();
                        }
                    } catch (Exception ignored) {
                    }
                    if (audioBytes != null) {
                        java.util.Arrays.fill(audioBytes, (byte) 0);
                    }
                }
                final String verdict = decision;
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        if ("proceed".equals(verdict)) {
                            proceedWake(ack);
                        } else {
                            String notice = "not_owner".equals(verdict)
                                    ? "👂 الصوت ده مش متسجل عند زميل — تجاهلت النداء"
                                    : "تعذّر التحقق من بصمة الصوت — تجاهلت النداء حفاظاً على الأمان";
                            Toast.makeText(ZimilWakeService.this, notice, Toast.LENGTH_SHORT).show();
                            main.postDelayed(new Runnable() {
                                @Override
                                public void run() {
                                    pausedForAck = false;
                                    startListening();
                                }
                            }, 800L);
                        }
                    }
                });
            }
        }).start();
    }

    private byte[] readAll(File f) {
        try (FileInputStream fis = new FileInputStream(f);
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int total = 0;
            int read;
            while ((read = fis.read(buffer)) != -1) {
                total += read;
                if (total > 2_000_000) {
                    return null;
                }
                out.write(buffer, 0, read);
            }
            return total > 0 ? out.toByteArray() : null;
        } catch (IOException ignored) {
            return null;
        }
    }

    private void speak(String text) {
        try {
            if (tts != null) {
                tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "zimil_wake_ack");
            }
        } catch (Exception ignored) {
        }
    }

    private void postBubbleLive() {
        new Thread(new Runnable() {
            @Override
            public void run() {
                postJson(BASE_URL + "/api/bubble/action",
                        jsonPair("action", "live"));
            }
        }).start();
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

    private JSONObject jsonPair(String key, String value) {
        try {
            return new JSONObject().put(key, value);
        } catch (Exception ignored) {
            return new JSONObject();
        }
    }

    private JSONObject postJson(String urlStr, JSONObject payload) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(6000);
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
                String cookies = CookieManager.getInstance().getCookie(BASE_URL);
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
    public void onDestroy() {
        running = false;
        setWakePref(false);
        main.removeCallbacksAndMessages(null);
        try {
            if (recognizer != null) {
                recognizer.destroy();
            }
        } catch (Exception ignored) {
        }
        recognizer = null;
        try {
            if (tts != null) {
                tts.stop();
                tts.shutdown();
            }
        } catch (Exception ignored) {
        }
        tts = null;
        super.onDestroy();
    }
}
