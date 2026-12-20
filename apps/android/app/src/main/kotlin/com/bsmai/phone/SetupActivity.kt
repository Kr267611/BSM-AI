package com.bsmai.phone

import android.Manifest
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.webkit.CookieManager
import android.webkit.WebStorage
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.browser.customtabs.CustomTabsIntent
import com.bsmai.phone.core.LinkUrls
import com.bsmai.phone.core.Pkce

/** First start and settings: connect this phone, allow notifications, battery unrestricted, disconnect. */
class SetupActivity : ComponentActivity() {
    private lateinit var list: LinearLayout
    private val askNotes = registerForActivityResult(ActivityResultContracts.RequestPermission()) { refresh() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        list = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(32), dp(24), dp(32))
        }
        setContentView(ScrollView(this).apply { addView(list) })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun text(value: String, size: Float, bold: Boolean = false, top: Int = 0, color: Int = R.color.ink): TextView =
        TextView(this).apply {
            text = value
            textSize = size
            setTextColor(getColor(color))
            if (bold) typeface = Typeface.DEFAULT_BOLD
            setPadding(0, dp(top), 0, 0)
            list.addView(this)
        }

    private fun button(label: String, onClick: () -> Unit): Button = Button(this).apply {
        text = label
        isAllCaps = false
        setOnClickListener { onClick() }
        list.addView(this, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(8)
        })
    }

    private fun step(title: String, done: Boolean, detail: String, action: Pair<String, () -> Unit>?) {
        text((if (done) "✓ " else "• ") + title, 17f, bold = true, top = 20)
        text(detail, 14f, top = 4)
        if (!done && action != null) button(action.first, action.second)
    }

    private fun refresh() {
        list.removeAllViews()
        val vault = Vault(this)
        val paired = vault.paired
        val signedIn = paired && vault[Vault.TOKEN] != null
        text("BSM AI on this phone", 24f, bold = true)
        text("BSM AI opens apps, WhatsApp chats and the call screen on this phone when you ask it, from this app or from " +
            "BSM AI on your computer. You press Send or Call yourself.", 15f, top = 8)
        intent.getStringExtra(EXTRA_MESSAGE)?.let { text(it, 15f, bold = true, top = 16) }

        step(
            "Connect this phone",
            done = signedIn,
            detail = when {
                signedIn -> "Connected as ${vault[Vault.EMAIL] ?: "you"} (${vault[Vault.DEVICE_NAME] ?: "this phone"})."
                paired -> "Sign in again to use the chat on this phone."
                else -> "Chrome opens: sign in with Google and approve. No key to copy."
            },
            action = (if (paired) "Sign in again" else "Connect this phone") to ::connect,
        )
        if (Build.VERSION.SDK_INT >= 33) {
            val granted = checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
            step(
                "Allow notifications",
                done = granted,
                detail = "When BSM AI opens an app while you are not in this app, it asks you to tap a notification.",
                action = "Allow notifications" to { askNotes.launch(Manifest.permission.POST_NOTIFICATIONS) },
            )
        }
        val power = getSystemService(PowerManager::class.java)
        step(
            "Battery: Unrestricted",
            done = power.isIgnoringBatteryOptimizations(packageName),
            detail = "Keeps BSM AI connected when the screen is off. Some phones also need BSM AI allowed under Auto-start.",
            action = "Open the battery setting" to ::battery,
        )

        if (signedIn) {
            button("Open the chat") {
                startActivity(Intent(this, MainActivity::class.java))
                finish()
            }
            button("Disconnect this phone", ::confirmDisconnect)
        }
        text("Version ${BuildConfig.VERSION_NAME}", 12f, top = 28, color = R.color.ink).alpha = 0.6f
    }

    private fun phoneName(): String {
        val maker = Build.MANUFACTURER.replaceFirstChar { it.uppercase() }
        val model = Build.MODEL ?: ""
        return (if (model.lowercase().startsWith(maker.lowercase())) model else "$maker $model").trim().take(60).ifEmpty { "Android" }
    }

    private fun connect() {
        val verifier = Pkce.verifier()
        Vault(this).put(Vault.VERIFIER to verifier)
        val url = Uri.parse(LinkUrls.start(BuildConfig.WEB_URL, Pkce.challenge(verifier), phoneName()))
        try {
            CustomTabsIntent.Builder().build().launchUrl(this, url)
        } catch (e: ActivityNotFoundException) {
            AlertDialog.Builder(this).setMessage("Install or turn on Chrome to connect this phone.").setPositiveButton("OK", null).show()
        }
    }

    private fun battery() {
        try {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        } catch (e: ActivityNotFoundException) {
            runCatching { startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) }
        }
    }

    private fun confirmDisconnect() {
        AlertDialog.Builder(this)
            .setTitle("Disconnect this phone?")
            .setMessage("BSM AI will no longer reach this phone, and the chat here signs out. You can connect it again later.")
            .setPositiveButton("Disconnect") { _, _ ->
                startService(Intent(this, PhoneService::class.java).setAction(PhoneService.ACTION_DISCONNECT))
                WebStorage.getInstance().deleteAllData()
                CookieManager.getInstance().removeAllCookies(null)
                list.postDelayed({ refresh() }, 500)
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    companion object {
        const val EXTRA_MESSAGE = "message"
    }
}
