package com.bsmai.phone

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.content.FileProvider
import com.bsmai.phone.core.Versions
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Request
import java.io.File
import java.io.IOException

/**
 * App updates: ask the server which version is out (at start and once a day), say "BSM AI <version> is ready",
 * and on Install download the APK, check its SHA-256 against the release's .sha256 file and open Android's installer.
 * Android itself only installs it over this app if it is signed with the same key.
 */
object Updater {
    const val DAMAGED = "The download was damaged. Try again."
    const val NO_DOWNLOAD = "Could not download the update. Check the internet and try again."
    const val ALLOW_INSTALL = "Allow BSM AI to install updates, then tap Install again."
    private const val PREFS = "updates"
    private const val NOTE_ID = 3
    private const val DAY_MS = 24L * 60 * 60 * 1000
    private const val APK_TYPE = "application/vnd.android.package-archive"

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun field(body: JsonObject, name: String): String? =
        body[name]?.let { runCatching { it.jsonPrimitive.contentOrNull }.getOrNull() }

    /** The newer version the server offered last, if this app is still older than it. */
    fun offered(context: Context): Versions.Offer? {
        val p = prefs(context)
        return Versions.offer(BuildConfig.VERSION_NAME, p.getString("version", null), p.getString("url", null), p.getString("sha256_url", null))
    }

    /** Ask the server (blocking: call off the main thread). Notifies once per new version. */
    fun check(context: Context) {
        val body = runCatching { Api.phoneVersion() }.getOrNull() ?: return
        val offer = Versions.offer(BuildConfig.VERSION_NAME, field(body, "version"), field(body, "url"), field(body, "sha256_url"))
        val p = prefs(context)
        p.edit().putLong("checked", System.currentTimeMillis()).apply()
        if (offer == null) {
            p.edit().remove("version").remove("url").remove("sha256_url").apply()
            return
        }
        p.edit().putString("version", offer.version).putString("url", offer.url).putString("sha256_url", offer.sha256Url).apply()
        if (p.getString("notified", null) != offer.version && notify(context, offer)) {
            p.edit().putString("notified", offer.version).apply()
        }
    }

    /** Ask again if the last answer is a day old (the phone's clock, so deep sleep counts too). */
    fun checkIfDue(context: Context) {
        val since = System.currentTimeMillis() - prefs(context).getLong("checked", 0)
        if (since !in 0L until DAY_MS) check(context)
    }

    private fun notify(context: Context, offer: Versions.Offer): Boolean {
        val manager = context.getSystemService(NotificationManager::class.java)
        val allowed = Build.VERSION.SDK_INT < 33 ||
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        if (!allowed || !manager.areNotificationsEnabled()) return false
        Channels.create(context)
        fun open(request: Int, install: Boolean) = PendingIntent.getActivity(
            context, request,
            Intent(context, SetupActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(SetupActivity.EXTRA_INSTALL, install),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val note = NotificationCompat.Builder(context, Channels.UPDATE)
            .setSmallIcon(R.drawable.ic_stat_bsm)
            .setContentTitle("BSM AI ${offer.version} is ready")
            .setContentText("Tap Install to update this app.")
            .setAutoCancel(true)
            .setContentIntent(open(10, install = false))
            .addAction(0, "Install", open(11, install = true))
            .build()
        manager.notify(NOTE_ID, note)
        return true
    }

    /** False (and opens the setting) when this app may not install updates yet. */
    fun mayInstall(activity: Activity): Boolean {
        if (activity.packageManager.canRequestPackageInstalls()) return true
        runCatching {
            activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + activity.packageName)))
        }
        return false
    }

    /** Download the offered APK and check it (blocking). Throws IOException with a message for the person. */
    fun download(context: Context, offer: Versions.Offer): File {
        val dir = File(context.cacheDir, "updates")
        dir.deleteRecursively()
        if (!dir.mkdirs()) throw IOException(NO_DOWNLOAD)
        val apk = File(dir, "BSM-AI-${offer.version}.apk")
        try {
            val expected = Versions.parseSha256(get(offer.sha256Url) { it.string() }) ?: throw IOException(DAMAGED)
            get(offer.url) { body -> body.byteStream().use { input -> apk.outputStream().use { input.copyTo(it) } } }
            val actual = apk.inputStream().use { Versions.sha256Hex(it) }
            if (actual != expected) throw IOException(DAMAGED)
            return apk
        } catch (e: IOException) {
            apk.delete()
            throw if (e.message == DAMAGED) e else IOException(NO_DOWNLOAD, e)
        }
    }

    private fun <T> get(url: String, read: (okhttp3.ResponseBody) -> T): T =
        Api.http.newCall(Request.Builder().url(url).build()).execute().use { r ->
            val body = r.body
            if (!r.isSuccessful || body == null) throw IOException(NO_DOWNLOAD)
            read(body)
        }

    /** Hand the checked APK to Android's installer, which asks the person to confirm. */
    fun install(activity: Activity, apk: File) {
        val uri = FileProvider.getUriForFile(activity, activity.packageName + ".files", apk)
        activity.startActivity(
            Intent(Intent.ACTION_VIEW).setDataAndType(uri, APK_TYPE).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
        )
        activity.getSystemService(NotificationManager::class.java).cancel(NOTE_ID)
    }
}
