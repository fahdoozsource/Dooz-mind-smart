// TEMPLATE (Record 60, Claude live spec) — the JavaScript bridge the
// web UI calls in the APK: window.ZimilNative.startLive(). Kept tiny
// on purpose: the whole live conversation (orb states, panel, drag
// to end, screen-share frames, attach upload) lives in
// ZimilLiveOverlay; this class only forwards the calls. Starting
// live stops the secret-word wake service (single mic owner rule).
package ai.zimil.app;

import android.content.Context;
import android.webkit.JavascriptInterface;

public class ZimilNative {

    private final Context ctx;

    public ZimilNative(Context ctx) {
        this.ctx = ctx;
    }

    @JavascriptInterface
    public void startLive() {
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
