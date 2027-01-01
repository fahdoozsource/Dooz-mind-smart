// JavaScript bridge used by the WebView. The Activity context is supplied
// by the generated MainActivity in the Android build workflow.
package ai.zimil.app;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.webkit.JavascriptInterface;

public class ZimilNative {

    private final Context ctx;

    public ZimilNative(Context ctx, String webUserAgent) {
        this.ctx = ctx.getApplicationContext();
        try {
            this.ctx.getSharedPreferences("zimil_native", Context.MODE_PRIVATE)
                    .edit().putString("web_user_agent", webUserAgent == null ? "" : webUserAgent).apply();
        } catch (Exception ignored) {
        }
    }

    @JavascriptInterface
    public void startLive() {
        if (ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            try {
                Intent settings = new Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + ctx.getPackageName()));
                settings.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(settings);
            } catch (Exception ignored) {
            }
            return;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(ctx)) {
            try {
                Intent settings = new Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + ctx.getPackageName()));
                settings.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(settings);
            } catch (Exception ignored) {
            }
            return;
        }
        ZimilLiveOverlay.startLive(ctx);
    }

    @JavascriptInterface
    public void stopLive() {
        ZimilLiveOverlay.stopLive(ctx);
    }

    @JavascriptInterface
    public boolean isLive() {
        return ZimilLiveOverlay.running;
    }
}
