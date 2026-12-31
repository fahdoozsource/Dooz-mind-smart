/**
 * ZiMiL — Public FAQ Edge Cache Cloudflare Worker (v2.3.4)
 * Purpose: Sits in front of /api/guest/chat for external sites (e.g., Dooz Fix Phone).
 * - Answers repeated visitor questions from Cloudflare Cache in ~20ms (even if Termux is sleeping!).
 * - Keeps ZIMIL_GUEST_URL strictly server-side (env secret — NEVER exposed to the browser!).
 * - Enforces 600-char limit and returns friendly Arabic errors for 429 or offline origin.
 *
 * Required Cloudflare secret/env:
 *   ZIMIL_GUEST_URL = https://<your-tunnel-domain>/api/guest/chat
 */

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": env.ALLOWED_ORIGIN || "*",
          "Access-Control-Allow-Methods": "POST, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type",
        },
      });
    }
    if (request.method !== "POST" || !url.pathname.endsWith("/api/zimil-chat")) {
      return new Response(JSON.stringify({ ok: false, error: "Not found" }), {
        status: 404,
        headers: { "Content-Type": "application/json; charset=utf-8" },
      });
    }

    let body = {};
    try {
      body = await request.json();
    } catch {
      return jsonResp({ ok: false, error: "طلب غير صالح." }, 400, env);
    }

    const message = String(body.message || "").trim();
    if (!message) return jsonResp({ ok: false, error: "اكتب سؤالك أولاً." }, 400, env);
    if (message.length > 600) {
      return jsonResp({ ok: false, error: "الحد الأقصى للرسالة 600 حرف." }, 400, env);
    }

    // Cache key normalized so repeated/common FAQs hit the edge in ~20ms
    const norm = message.toLowerCase().replace(/\s+/g, " ");
    const cacheKey = new Request(
      `${url.origin}/__zimil_faq_cache?q=${encodeURIComponent(norm)}`,
      { method: "GET" }
    );
    // Shared edge caching is opt-in: guest prompts can contain personal text,
    // and this worker cannot reliably distinguish public FAQs from private input.
    // Enable only for a dedicated public-FAQ endpoint with no user-specific context.
    const cacheEnabled = String(env.FAQ_CACHE_ENABLED || "").trim() === "1";
    const cache = caches.default;
    if (cacheEnabled) {
      const cached = await cache.match(cacheKey);
      if (cached) {
        const hitData = await cached.json();
        return jsonResp({ ...hitData, edge_cache: true }, 200, env);
      }
    }

    const target = String(env.ZIMIL_GUEST_URL || "").trim();
    if (!target) {
      return jsonResp({ ok: false, error: "المساعد غير مفعّل مؤقتاً — حاول لاحقاً." }, 503, env);
    }

    try {
      const upstream = await fetch(target, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "CF-Connecting-IP": request.headers.get("CF-Connecting-IP") || "",
        },
        body: JSON.stringify({ message }),
      });

      if (upstream.status === 429) {
        return jsonResp({ ok: false, error: "ضغط مؤقت على المساعد — استنى دقيقة وجرّب تاني." }, 429, env);
      }
      if (!upstream.ok) {
        return jsonResp({ ok: false, error: "السيرفر في استراحة مؤقتة — جرّب بعد قليل." }, 502, env);
      }

      const data = await upstream.json();
      const payload = {
        ok: Boolean(data.ok),
        reply: String(data.reply || ""),
        source: String(data.source || "zimil"),
        edge_cache: false,
      };
      // Cache only after an explicit owner opt-in; see FAQ_CACHE_ENABLED.
      const ttl = Number(env.FAQ_CACHE_TTL || 21600);
      if (cacheEnabled && payload.ok && payload.reply) {
        ctx.waitUntil(
          cache.put(
            cacheKey,
            new Response(JSON.stringify(payload), {
              headers: {
                "Content-Type": "application/json; charset=utf-8",
                "Cache-Control": `public, max-age=${ttl}`,
              },
            })
          )
        );
      }
      return jsonResp(payload, 200, env);
    } catch {
      return jsonResp({ ok: false, error: "تعذر الوصول لـ Zimil الآن — السيرفر غير متصل مؤقتاً." }, 503, env);
    }
  },
};

function jsonResp(obj, status, env) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Access-Control-Allow-Origin": env.ALLOWED_ORIGIN || "*",
    },
  });
}
