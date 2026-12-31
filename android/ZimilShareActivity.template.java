// TEMPLATE (Record 54, Java edition) — ZiMiL share receiver activity.
// Transparent helper launched by the Live overlay buttons:
//   mode=screen  -> asks the SYSTEM screen-capture consent (Android
//                   forces this dialog on EVERY use — that is Android's
//                   own protection, and the owner approves each time),
//                   then hands the projection token to the overlay
//                   service, which streams JPEG frames to the local
//                   ZiMiL server (loopback only).
//   mode=attach  -> system file picker; the chosen file (<=20MB) is
//                   base64-uploaded to the local server's
//                   /api/attach/upload and saved under data/attachments.
// No data leaves the phone: everything posts to 127.0.0.1.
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
    private static final int MAX_ATTACH = 20 * 1024 * 1024;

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

    private void uploadPicked(Uri uri) {
        try {
            InputStream in = getContentResolver().openInputStream(uri);
            if (in == null) {
                toast("ما قدرتش أفتح الملف المختار");
                finish();
                return;
            }
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[65536];
            int total = 0;
            int r;
            boolean tooBig = false;
            while ((r = in.read(chunk)) != -1) {
                total += r;
                if (total > MAX_ATTACH) {
                    tooBig = true;
                    break;
                }
                buf.write(chunk, 0, r);
            }
            in.close();
            if (tooBig) {
                toast("الملف أكبر من ٢٠ ميجا — اختار ملف أصغر");
                finish();
                return;
            }
            JSONObject payload = new JSONObject();
            payload.put("name", displayName(uri));
            payload.put("data_b64", Base64.encodeToString(buf.toByteArray(), Base64.NO_WRAP));
            JSONObject resp = postJson(BASE + "/api/attach/upload", payload);
            if (resp != null && resp.optBoolean("ok")) {
                toast("وصل المرفق لزميل: " + resp.optString("file", ""));
            } else {
                toast("ما قدرتش أوصل المرفق للسيرفر المحلي — اتأكد إن ZiMiL شغال");
            }
        } catch (Exception e) {
            toast("حصلت مشكلة أثناء إرسال المرفق");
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
