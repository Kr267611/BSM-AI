package com.bsmai.phone

import android.content.Intent
import android.os.Bundle
import android.widget.TextView
import androidx.activity.ComponentActivity
import com.bsmai.phone.core.LinkUrls
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive

/** Chrome hands the /link page's one-time code back here (bsmai://linked?code=...); the app trades it with its verifier. */
class LinkActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(TextView(this).apply {
            text = "Connecting…"
            textSize = 18f
            setPadding(64, 160, 64, 64)
        })
        handle(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(intent: Intent) {
        val uri = intent.data?.toString() ?: return back(null)
        if (LinkUrls.cancelled(uri)) return back("Connecting was cancelled.")
        val code = LinkUrls.code(uri) ?: return back("This link is not valid. Tap Connect this phone again.")
        val verifier = Vault(this)[Vault.VERIFIER] ?: return back("Tap Connect this phone again.")
        Thread {
            val result = runCatching { Api.exchange(code, verifier) }
            runOnUiThread {
                result.fold(::paired) { back(it.message ?: "Could not connect. Please try again.") }
            }
        }.start()
    }

    private fun paired(out: JsonObject) {
        val value = { k: String -> runCatching { out[k]?.jsonPrimitive?.contentOrNull }.getOrNull() }
        val vault = Vault(this)
        val oldId = vault[Vault.DEVICE_ID]
        val newId = value("device_id")
        val token = value("token")
        if (newId == null || value("device_key") == null || token == null) return back("Could not connect. Please try again.")
        vault.put(
            Vault.DEVICE_ID to newId, Vault.DEVICE_KEY to value("device_key"), Vault.DEVICE_NAME to value("name"),
            Vault.TOKEN to token, Vault.EMAIL to value("email"), Vault.USER_NAME to value("user_name"), Vault.VERIFIER to null,
        )
        if (oldId != null && oldId != newId) Thread { runCatching { Api.removeDevice(oldId, token) } }.start()
        PhoneService.reconnect(this)
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        finish()
    }

    private fun back(message: String?) {
        val setup = Intent(this, SetupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        if (message != null) setup.putExtra(SetupActivity.EXTRA_MESSAGE, message)
        startActivity(setup)
        finish()
    }
}
