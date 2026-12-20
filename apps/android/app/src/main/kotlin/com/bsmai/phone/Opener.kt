package com.bsmai.phone

import android.Manifest
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.core.app.NotificationCompat
import com.bsmai.phone.core.AppEntry
import com.bsmai.phone.core.ContactMatch
import com.bsmai.phone.core.IntentSpec
import com.bsmai.phone.core.PhoneError
import com.bsmai.phone.core.PhoneTools
import com.bsmai.phone.core.Step
import kotlinx.serialization.json.JsonElement

/**
 * Runs one planned step on the phone. Android lets an app open another app only while its own screen is in front;
 * otherwise the phone shows a notification and the person taps it (the result tells the AI which happened).
 */
object Opener {
    private var nextRequest = 1000

    fun installedApps(context: Context): List<AppEntry> {
        val pm = context.packageManager
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        return pm.queryIntentActivities(launcher, 0)
            .map { AppEntry(it.loadLabel(pm).toString(), it.activityInfo.packageName) }
            .filter { it.pkg != context.packageName }
            .distinctBy { it.pkg }
    }

    fun run(context: Context, step: Step): JsonElement = when (step) {
        is Step.Apps -> PhoneTools.appsResult(step.list)
        is Step.Launch -> {
            val intent = context.packageManager.getLaunchIntentForPackage(step.app.pkg)
                ?: throw PhoneError("${step.app.name} cannot be opened on this phone.")
            show(context, intent, step.app.name)
        }
        is Step.Open -> show(context, intentFor(context, step), step.what)
        is Step.FindContact -> PhoneTools.contactsResult(step.query, ContactMatch.search(step.query, Contacts.read(context)))
    }

    private fun build(spec: IntentSpec, pkg: String?): Intent {
        val intent = if (spec.category != null) {
            Intent.makeMainSelectorActivity(spec.action, spec.category)
        } else {
            Intent(spec.action, spec.data?.let(Uri::parse))
        }
        if (spec.type != null) intent.type = spec.type  // a share: no data, so nothing is cleared
        spec.text?.let { intent.putExtra(Intent.EXTRA_TEXT, it) }
        if (pkg != null) intent.setPackage(pkg)
        return intent
    }

    private fun intentFor(context: Context, step: Step.Open): Intent {
        val pm = context.packageManager
        val first = build(step.spec, step.spec.pkg)
        if (first.resolveActivity(pm) != null) return first
        step.fallbackPkg?.let { build(step.spec, it) }?.takeIf { it.resolveActivity(pm) != null }?.let { return it }
        throw PhoneError(if (step.spec.pkg != null) "${step.what} is not installed on this phone." else "No app on this phone opens ${step.what}.")
    }

    private fun show(context: Context, intent: Intent, what: String): JsonElement {
        val shown = present(context, intent, "Tap to open $what", "BSM AI wants to open $what for you.")
            ?: throw PhoneError("BSM AI is in the background on the phone and its notifications are off, so it cannot open " +
                "$what. Ask the person to open BSM AI on the phone and ask again.")
        return PhoneTools.outcome(what, shown)
    }

    /**
     * Opens `intent` now when BSM AI is in front or its Accessibility service is on (Android lets an app with a bound
     * Accessibility service open apps from the background) (true), otherwise posts a notification the person taps
     * (false); null when it can do neither (in the background with notifications off).
     */
    fun present(context: Context, intent: Intent, title: String, text: String): Boolean? {
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (App.foreground || ScreenService.instance != null) {
            Handler(Looper.getMainLooper()).post { context.startActivity(intent) }
            return true
        }
        val allowed = Build.VERSION.SDK_INT < 33 ||
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        val manager = context.getSystemService(NotificationManager::class.java)
        if (!allowed || !manager.areNotificationsEnabled()) return null
        val request = synchronized(this) { nextRequest++ }
        val tap = PendingIntent.getActivity(context, request, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val note = NotificationCompat.Builder(context, Channels.OPEN)
            .setSmallIcon(R.drawable.ic_stat_bsm)
            .setContentTitle(title)
            .setContentText(text)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setContentIntent(tap)
            .build()
        manager.notify(request, note)
        return false
    }
}
