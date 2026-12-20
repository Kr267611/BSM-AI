package com.bsmai.phone

import android.accessibilityservice.AccessibilityService
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.text.TextUtils
import android.view.ContextThemeWrapper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * The bar at the top of the screen while BSM AI uses the phone: "BSM AI is using your phone" and Stop; while a card
 * waits in the chat, "Waiting for your OK in BSM AI" and Open. An Accessibility overlay needs no extra permission and
 * is never part of what BSM AI reads. Safe to call from any thread.
 */
class ScreenBar(private val service: AccessibilityService, private val onStop: () -> Unit, private val onOpen: () -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private val windows = service.getSystemService(WindowManager::class.java)
    private var view: View? = null
    private var label: TextView? = null
    private var button: Button? = null
    private var waitingNow = false
    @Volatile private var area: Rect? = null

    fun show() = ui {
        if (view == null) add()
        set("")
    }

    fun hide() = ui {
        view?.let { runCatching { windows.removeView(it) } }
        view = null
        label = null
        button = null
        area = null
    }

    /** A card is waiting in the chat (`text` is its line); empty = back to "BSM AI is using your phone". */
    fun waiting(text: String) = ui { if (view != null) set(text) }

    /** Where the bar is on the screen, while it shows: taps there are refused. */
    fun rect(): Rect? = area

    private fun dp(v: Int) = (v * service.resources.displayMetrics.density).toInt()

    private fun add() {
        val context = ContextThemeWrapper(service, android.R.style.Theme_Material_Light_NoActionBar)
        val text = TextView(context).apply {
            setTextColor(0xFFFFFFFF.toInt())
            textSize = 14f
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
        }
        val press = Button(context).apply {
            isAllCaps = false
            setOnClickListener { if (waitingNow) onOpen() else onStop() }
        }
        val bar = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(service.getColor(R.color.accent))
            setPadding(dp(16), dp(6), dp(8), dp(6))
            addView(text, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
            addView(press, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT))
        }
        bar.viewTreeObserver.addOnGlobalLayoutListener {
            val at = IntArray(2)
            bar.getLocationOnScreen(at)
            area = Rect(at[0], at[1], at[0] + bar.width, at[1] + bar.height)
        }
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP
            // Below a camera notch, so the words and the button stay visible.
            if (Build.VERSION.SDK_INT >= 28) layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_NEVER
        }
        windows.addView(bar, params)
        view = bar
        label = text
        button = press
    }

    private fun set(text: String) {
        waitingNow = text.isNotBlank()
        label?.text = if (waitingNow) "Waiting for your OK in BSM AI: ${text.trim()}" else "BSM AI is using your phone"
        button?.text = if (waitingNow) "Open" else "Stop"
    }

    /** Runs on the main thread; from another thread, waits up to a second for it. */
    private fun ui(work: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            runCatching(work)
            return
        }
        val done = CountDownLatch(1)
        main.post {
            runCatching(work)
            done.countDown()
        }
        done.await(1, TimeUnit.SECONDS)
    }
}
