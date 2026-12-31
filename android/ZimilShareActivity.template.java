// TEMPLATE (Record 54, Java edition) — ZiMiL share receiver activity.
// Transparent helper launched by the Live overlay buttons:
//   mode=screen  -> asks the SYSTEM screen-capture consent (Android
//                   forces this dialog on EVERY use — that is Android's
//                   own protection, and the owner approves each time),
//                   then hands the projection token to the overlay
//                   service, which streams JPEG frames to the configured
//                   ZiMiL server (loopback by default; remote builds use HTTPS).
//   mode=attach  -> system file picker; the chosen file (<=20MB) is
//                   base64-uploaded to the local server's
//                   /api/attach/upload and saved under data/attachments on the configured server.
// The default build posts to loopback. Remote-server builds use the validated HTTPS base URL.
package ai.zimil.app;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.webkit.CookieManager;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public class ZimilShareActivity extends Activity {

    private static final int REQ_SCREEN = 5301;
    private static final int REQ_FILE = 5302;
    private static final String BASE = "http://127.0.0.1:8080";
    private static final int MAX_ATTACH = 20 * 1024 * 1024; // legacy single-shot path only

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String mode = "";
        try {
            mode = getIntent().getStringExtra("mode") == null
                    ? "" : getIntent().getStringExtra("mode");
        } catch (Exception ignored) {
        }
        try {
            if ("attach".equals(mode)) {
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.setType("*/*");
                i.addCategory(Intent.CATEGORY_OPENABLE);
                startActivityForResult(i, REQ_FILE);
            } else {
                MediaProjectionManager mpm = (MediaProjectionManager)
                        getSystemService(MEDIA_PROJECTION_SERVICE);
                startActivityForResult(mpm.createScreenCaptureIntent(), REQ_SCREEN);
            }
        } catch (Exception e) {
            toast("ما قدرتش أفتح طلب النظام — جرّب تاني");
            finish();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        try {
            if (requestCode == REQ_SCREEN) {
                if (resultCode == RESULT_OK && data != null) {
                    Intent svc = new Intent(this, ZimilLiveOverlay.class);
                    svc.putExtra("mode", "screen");
                    svc.putExtra("result_code", resultCode);
                    svc.putExtra("data", data);
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        startForegroundService(svc);
                    } else {
                        startService(svc);
                    }
                } else {
                    toast("مشاركة الشاشة اتلغت — موافقتك على طلب النظام مطلوبة كل مرة");
                }
                finish();
                return;
            }
            if (requestCode == REQ_FILE) {
                if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                    final Uri uri = data.getData();
                    new Thread(() -> uploadPicked(uri)).start();
                }
                // finish happens inside uploadPicked on completion paths;
                // if user cancelled we are simply done here:
                if (!(resultCode == RESULT_OK && data != null && data.getData() != null)) {
                    finish();
                }
            }
        } catch (Exception e) {
            finish();
        }
    }

    private String displayName(Uri uri) {
        String name = null;
        try {
            Cursor c = getContentResolver().query(uri,
                    new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
            if (c != null && c.moveToFirst()) {
                name = c.getString(0);
            }
            if (c != null) {
                c.close();
            }
        } catch (Exception ignored) {
        }
        if (name == null || name.isEmpty()) {
            String seg = uri.getLastPathSegment();
            name = seg == null ? "file" : seg;
        }
        return name;
    }

    private long pickedSize(Uri uri) {
        long size = -1;
        try {
            Cursor c = getContentResolver().query(uri,
                    new String[]{OpenableColumns.SIZE}, null, null, null);
            if (c != null && c.moveToFirst()) {
                size = c.getLong(0);
            }
            if (c != null) {
                c.close();
            }
        } catch (Exception ignored) {
        }
        if (size < 0) {
            try {
                android.os.ParcelFileDescriptor pfd =
                        getContentResolver().openFileDescriptor(uri, "r");
                if (pfd != null) {
                    size = pfd.getStatSize();
                    pfd.close();
                }
            } catch (Exception ignored) {
            }
        }
        return size;
    }

    private void uploadPicked(Uri uri) {
        // Record 55: chunked upload up to 1GB (512KB raw pieces stay
        // under the server's 1MB JSON cap; order is enforced server-side).
        try {
            long total = pickedSize(uri);
            InputStream in = getContentResolver().openInputStream(uri);
            if (in == null) {
                toast("ما قدرتش أفتح الملف المختار");
                finish();
                return;
            }
            if (total <= 0) {
                // Size unknown from the provider: stream once into the
                // legacy single-shot path only when it fits 20MB.
                ByteArrayOutputStream buf = new ByteArrayOutputStream();
                byte[] chunk0 = new byte[65536];
                int totalRead = 0;
                int r0;
                boolean tooBig = false;
                while ((r0 = in.read(chunk0)) != -1) {
                    totalRead += r0;
                    if (totalRead > MAX_ATTACH) {
                        tooBig = true;
                        break;
                    }
                    buf.write(chunk0, 0, r0);
                }
                in.close();
                if (tooBig) {
                    toast("حجم الملف مش معروف والملف كبير — اختار ملف من مزود بيعرض حجمه");
                    finish();
                    return;
                }
                JSONObject payload = new JSONObject();
                payload.put("name", displayName(uri));
                payload.put("data_b64", Base64.encodeToString(buf.toByteArray(), Base64.NO_WRAP));
                JSONObject resp = postJson(BASE + "/api/attach/upload", payload);
                toast(resp != null && resp.optBoolean("ok")
                        ? "وصل المرفق لزميل: " + resp.optString("file", "")
                        : "ما قدرتش أوصل المرفق — اتأكد إن ZiMiL شغال على الجهاز");
                finish();
                return;
            }
            if (total > 1024L * 1024L * 1024L) {
                in.close();
                toast("الملف أكبر من ١ جيجا — الحد الأقصى للرفع ١ جيجا");
                finish();
                return;
            }
            JSONObject begin = new JSONObject();
            begin.put("name", displayName(uri));
            begin.put("size", total);
            JSONObject bResp = postJson(BASE + "/api/attach/begin", begin);
            if (bResp == null || !bResp.optBoolean("ok")) {
                in.close();
                toast("السيرفر المحلي ما بدأش الرفع — اتأكد إن ZiMiL شغال");
                finish();
                return;
            }
            String uploadId = bResp.optString("upload_id", "");
            byte[] chunk = new byte[512 * 1024];
            long offset = 0;
            int r;
            boolean failed = false;
            while ((r = in.read(chunk)) != -1) {
                byte[] piece = new byte[r];
                System.arraycopy(chunk, 0, piece, 0, r);
                JSONObject pl = new JSONObject();
                pl.put("upload_id", uploadId);
                pl.put("offset", offset);
                pl.put("data_b64", Base64.encodeToString(piece, Base64.NO_WRAP));
                JSONObject cResp = postJson(BASE + "/api/attach/chunk", pl);
                if (cResp == null || !cResp.optBoolean("ok")) {
                    failed = true;
                    break;
                }
                offset += r;
            }
            in.close();
            if (failed) {
                toast("الرفع وقف في النص — جرّب تاني (القطع اللي وصلت محفوظة في جلسة الرفع)");
                finish();
                return;
            }
            JSONObject fResp = postJson(BASE + "/api/attach/finish",
                    new JSONObject().put("upload_id", uploadId));
            toast(fResp != null && fResp.optBoolean("ok")
                    ? "وصل المرفق كاملًا لزميل: " + fResp.optString("file", "")
                    : "الملف وصل لكن الختم ما كملش — قولي وأنا أكمله");
        } catch (Exception e) {
            toast("حصلت مشكلة أثناء رفع المرفق");
        }
        finish();
    }

    private JSONObject postJson(String urlStr, JSONObject payload) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(5000);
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

    private void toast(final String msg) {
        try {
            Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
        } catch (Exception ignored) {
        }
    }
}
