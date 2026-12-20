package com.bsmai.phone

import android.app.Activity
import android.app.Application
import android.os.Bundle

/** Knows whether one of this app's screens is in front: only then may it open another app straight away. */
class App : Application() {
    override fun onCreate() {
        super.onCreate()
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityResumed(activity: Activity) {
                resumed++
            }

            override fun onActivityPaused(activity: Activity) {
                resumed = maxOf(0, resumed - 1)
            }

            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {}
            override fun onActivityStarted(activity: Activity) {}
            override fun onActivityStopped(activity: Activity) {}
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
            override fun onActivityDestroyed(activity: Activity) {}
        })
    }

    companion object {
        @Volatile
        private var resumed = 0

        /** True while a BSM AI screen is on top (Android lets a foreground app open other apps). */
        val foreground: Boolean get() = resumed > 0
    }
}
