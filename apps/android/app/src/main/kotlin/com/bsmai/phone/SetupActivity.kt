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
import com.bsmai.phone.core.Versions

/**
 * First start and settings: connect this phone, notifications, contacts, battery unrestricted, screen control
 * (Accessibility), updates, disconnect.
 */
class SetupActivity : ComponentActivity() {
    private lateinit var list: LinearLayout
    private val askNotes = registerForActivityResult(ActivityResultContracts.RequestPermission()) { refresh() }
    private var askedFromChat = false  // opened only to ask for contacts: go back to the chat after
    private var contactsBlocked = false  // Android did not ask (refused before): send the person to app settings
    private val askContacts = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        contactsBlocked = !granted && !shouldShowRequestPermissionRationale(Manifest.permission.READ_CONTACTS)
        if (askedFromChat && (granted || !contactsBlocked)) {
            askedFromChat = false
            finish()
        } else {
            askedFromChat = false
            refresh()
        }
    }
    private var note: String? = null  // what happened to the last Install
    private var downloading: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        list = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(32), dp(24), dp(32))
        }
        setContentView(ScrollView(this).apply { addView(list) })
        Thread {
            Updater.check(applicationContext)
            runOnUiThread { if (!isDestroyed) refresh() }
        }.start()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        if (intent.getBooleanExtra(EXTRA_ASK_CONTACTS, false)) {  // the AI was asked to find a contact
            intent.removeExtra(EXTRA_ASK_CONTACTS)
            if (Contacts.allowed(this)) finish() else {
                askedFromChat = true
                askContacts.launch(Manifest.permission.READ_CONTACTS)
            }
        }
        if (intent.getBooleanExtra(EXTRA_INSTALL, false)) {  // Install on the update notification
            intent.removeExtra(EXTRA_INSTALL)
            Updater.offered(this)?.let(::install)
        }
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
            "BSM AI on your computer. Sending, paying or calling always needs your OK in the chat.", 15f, top = 8)
        intent.getStringExtra(EXTRA_MESSAGE)?.let { text(it, 15f, bold = true, top = 16) }
        Updater.offered(this)?.let { offer ->
            step(
                "BSM AI ${offer.version} is ready",
                done = false,
                detail = downloading ?: note ?: "Install it to get the newest BSM AI. This phone stays connected.",
                action = if (downloading == null) "Install" to { install(offer) } else null,
            )
        }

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
        step(
            "Allow contacts",
            done = Contacts.allowed(this),
            detail = "So BSM AI can find a number when you ask it to message or call someone by name. Only the few " +
                "contacts that match the name go to BSM AI." +
                (if (contactsBlocked) " Android will not ask again: open app settings, Permissions, Contacts, Allow." else ""),
            action = if (contactsBlocked) "Open app settings" to ::appSettings
            else "Allow contacts" to { askContacts.launch(Manifest.permission.READ_CONTACTS) },
        )
        val power = getSystemService(PowerManager::class.java)
        step(
            "Battery: Unrestricted",
            done = power.isIgnoringBatteryOptimizations(packageName),
            detail = "Keeps BSM AI connected when the screen is off. Some phones also need BSM AI allowed under Auto-start.",
            action = "Open the battery setting" to ::battery,
        )
        val screenOn = ScreenService.on(this)
        if (Build.VERSION.SDK_INT >= 33 && !screenOn) {
            step(
                "Allow restricted settings",
                done = false,
                detail = "Android blocks the next step for apps not from the Play Store until you allow it: open App " +
                    "info, tap the ⋮ menu, then Allow restricted settings.",
                action = "Open App info" to ::appSettings,
            )
        }
        step(
            "Turn on BSM AI in Accessibility",
            done = screenOn,
            detail = "Lets BSM AI read the screen and tap and type for you after you approve a plan. A bar with Stop " +
                "shows while it works. Sending or paying always asks you first.",
            action = "Open Accessibility settings" to ::accessibility,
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

    private fun install(offer: Versions.Offer) {
        if (downloading != null) return
        if (!Updater.mayInstall(this)) {
            note = Updater.ALLOW_INSTALL
            refresh()
            return
        }
        note = null
        downloading = "Downloading BSM AI ${offer.version}…"
        refresh()
        Thread {
            val result = runCatching { Updater.download(applicationContext, offer) }
            runOnUiThread {
                downloading = null
                if (isDestroyed) return@runOnUiThread
                result.onSuccess { Updater.install(this, it) }.onFailure { note = it.message ?: Updater.NO_DOWNLOAD }
                refresh()
            }
        }.start()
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

    private fun appSettings() {
        runCatching { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
    }

    private fun accessibility() {
        runCatching { startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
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
        const val EXTRA_INSTALL = "install"
        const val EXTRA_ASK_CONTACTS = "ask_contacts"
    }
}
