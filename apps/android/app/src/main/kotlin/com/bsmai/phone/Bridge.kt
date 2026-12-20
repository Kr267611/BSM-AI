package com.bsmai.phone

import android.net.Uri
import android.webkit.WebView
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * The website's app functions (apps/web/src/lib/desktop.ts): window.bsmPhone.save_token / voice_state / signed_out.
 * The message channel exists only for the website's own origin, so no other page can call them.
 */
object Bridge {
    private const val HOST = "bsmPhoneHost"
    private val SCRIPT = """
        (function () {
          if (window.bsmPhone || !window.$HOST) return;
          var send = function (m) { window.$HOST.postMessage(JSON.stringify(m)); };
          window.bsmPhone = {
            save_token: function (t) { send({ fn: "save_token", token: String(t || "") }); return Promise.resolve(); },
            voice_state: function (on) { send({ fn: "voice_state", on: !!on }); return Promise.resolve(); },
            signed_out: function () { send({ fn: "signed_out" }); return Promise.resolve(); }
          };
        })();
    """.trimIndent()

    fun supported(): Boolean = WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)

    /** Call once, before the first page loads. */
    fun install(webView: WebView, origin: String, onToken: (String) -> Unit, onSignedOut: () -> Unit) {
        if (!supported()) return
        WebViewCompat.addWebMessageListener(webView, HOST, setOf(origin)) { _, message, sourceOrigin, isMainFrame, _ ->
            if (!isMainFrame || sourceOrigin.toString().trimEnd('/') != origin) return@addWebMessageListener
            val o = runCatching { Json.parseToJsonElement(message.data ?: "").jsonObject }.getOrNull()
                ?: return@addWebMessageListener
            when (o["fn"]?.jsonPrimitive?.contentOrNull) {
                "save_token" -> o["token"]?.jsonPrimitive?.contentOrNull?.takeIf { it.isNotEmpty() }?.let(onToken)
                "signed_out" -> onSignedOut()
            }
        }
    }

    /** Defines window.bsmPhone on a page of the website (call when each page finishes loading). */
    fun inject(webView: WebView, url: Uri, origin: String) {
        if (supported() && Origin.of(url) == origin) webView.evaluateJavascript(SCRIPT, null)
    }
}

object Origin {
    /** "https://host" (with ":port" when not the default), the way a browser writes an origin. */
    fun of(uri: Uri): String {
        val scheme = uri.scheme?.lowercase() ?: return ""
        val host = uri.host?.lowercase() ?: return ""
        return if (uri.port == -1) "$scheme://$host" else "$scheme://$host:${uri.port}"
    }
}
