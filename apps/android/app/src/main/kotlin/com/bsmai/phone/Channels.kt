package com.bsmai.phone

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context

/** Notification channels: the quiet "connected" one, and the one that asks the person to tap to open an app. */
object Channels {
    const val LINK = "link"
    const val OPEN = "open"
    const val UPDATE = "update"

    fun create(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(LINK, "Connection", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shows that BSM AI is connected to this phone."
            },
        )
        manager.createNotificationChannel(
            NotificationChannel(OPEN, "Open requests", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "BSM AI asks you to tap to open an app it was asked to open."
            },
        )
        manager.createNotificationChannel(
            NotificationChannel(UPDATE, "Updates", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "A new version of BSM AI is ready."
            },
        )
    }
}
