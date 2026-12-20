package com.bsmai.phone

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.app.KeyguardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Base64
import android.util.DisplayMetrics
import android.view.Display
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import androidx.annotation.RequiresApi
import com.bsmai.phone.core.Bounds
import com.bsmai.phone.core.Element
import com.bsmai.phone.core.GlobalKey
import com.bsmai.phone.core.Intents
import com.bsmai.phone.core.PhoneError
import com.bsmai.phone.core.Safety
import com.bsmai.phone.core.Scale
import com.bsmai.phone.core.ScreenList
import com.bsmai.phone.core.ScreenNode
import com.bsmai.phone.core.ScreenReader
import com.bsmai.phone.core.ScreenStep
import com.bsmai.phone.core.ScreenTools
import com.bsmai.phone.core.Sessions
import com.bsmai.phone.core.WhatsAppSend
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.roundToInt

/**
 * Screen control: reads the app in front as a short element list and taps, types, scrolls and takes screenshots, only
 * for a screen session the person approved in the chat (screen_start). PhoneService calls [handle] on its calls thread.
 */
class ScreenService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())
    private val sessions = Sessions { SystemClock.elapsedRealtime() }
    @Volatile private var lastChange = 0L

    // The latest list the AI was given: its refs point into `kept` (ScreenNode.key is an index there).
    private var list: ScreenList? = null
    private var kept: List<AccessibilityNodeInfo> = emptyList()
    private var depths: List<Int> = emptyList()
    private var cut = false  // the latest read stopped at MAX_NODES, so deep subtrees may be incomplete
    private var shot: Pair<String, Scale>? = null  // the session and size of the last screenshot, for taps by x and y
    private var lastApp: String? = null  // the package of the latest list in this session
    private val bar by lazy { ScreenBar(this, ::stopPressed, ::openChat) }
    private val stopped = AtomicBoolean(false)  // Stop during send_whatsapp
    @Volatile private var cardWaiting = false  // the person may read a card for more than 2 minutes
    private val idleCheck = object : Runnable {
        override fun run() {
            val running = sessions.active ?: return
            if (cardWaiting) sessions.touch(running)
            if (sessions.idle()) {
                sessions.end(running)
                bar.hide()
            } else {
                main.postDelayed(this, 10_000)
            }
        }
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        listeners.forEach { it() }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        lastChange = SystemClock.uptimeMillis()
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        gone()
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        gone()
        super.onDestroy()
    }

    private fun gone() {
        if (instance !== this) return
        main.removeCallbacks(idleCheck)
        bar.hide()
        instance = null
        listeners.forEach { it() }
    }

    /** Runs one call and answers it; throws PhoneError with a message for the AI when it cannot. */
    fun handle(step: ScreenStep): JsonElement = when (step) {
        is ScreenStep.Start -> start(step.session)
        is ScreenStep.End -> {
            if (sessions.active == step.session) {
                sessions.end(step.session)
                main.removeCallbacks(idleCheck)
                bar.hide()
            }
            forget()
            ok()
        }
        is ScreenStep.Ask -> {
            if (sessions.active == step.session) {
                cardWaiting = step.text.isNotBlank()
                sessions.touch(step.session)
                bar.waiting(step.text)
            }
            ok()
        }
        is ScreenStep.SendWhatsApp -> sendWhatsApp(step)
        else -> act(step)
    }

    private fun start(id: String): JsonElement {
        if (locked()) throw PhoneError(LOCKED)
        sessions.start(id)
        forget()
        lastApp = null
        cardWaiting = false
        bar.show()
        main.removeCallbacks(idleCheck)
        main.postDelayed(idleCheck, 10_000)
        return try {
            answer("")
        } catch (e: PhoneError) {
            sessions.end(id)
            bar.hide()
            throw e
        }
    }

    /** Stop on the bar: every later call of this session answers that the person stopped it. */
    private fun stopPressed() {
        sessions.stop()
        stopped.set(true)
        main.removeCallbacks(idleCheck)
        bar.hide()
    }

    /** Open on the bar: the BSM AI chat, where the card waits. */
    private fun openChat() {
        runCatching { startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }

    private fun forget() {
        list = null
        kept = emptyList()
        depths = emptyList()
        shot = null
    }

    private fun act(step: ScreenStep): JsonElement {
        sessions.check(sessionOf(step))
        if (locked()) throw PhoneError(LOCKED)
        var front = roots()
        // The person opened BSM AI (the bar's Open) to answer a card: the app the session was using comes back first.
        ScreenTools.returnTo(front.pkg, packageName, lastApp)?.let { pkg ->
            packageManager.getLaunchIntentForPackage(pkg)?.let { launch ->
                startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                settle()
                front = roots()
            }
        }
        val goingHome = step is ScreenStep.Key && step.key == GlobalKey.HOME
        if (front.blocked != null && !goingHome) throw PhoneError(blockedText(front.blocked))
        when (step) {
            is ScreenStep.Read -> return read(step.query, front)
            is ScreenStep.Shot -> return screenshot(step.session)
            is ScreenStep.Tap -> {
                val e = ScreenTools.element(list, step.ref)
                ScreenTools.tapRefusal(e)?.let { throw PhoneError(it) }
                click(fresh(e), allowFinal = false)
            }
            is ScreenStep.TapAt -> tapAt(step)
            is ScreenStep.Type -> type(step)
            is ScreenStep.Swipe -> swipe(step)
            is ScreenStep.Key -> key(step.key)
            is ScreenStep.FinalTap -> {
                val e = list?.find(step.ref)
                ScreenTools.finalTapRefusal(e, step.buttonText)?.let { throw PhoneError(it) }
                click(fresh(e!!), allowFinal = true)
            }
            else -> throw PhoneError("The phone cannot do that.")
        }
        settle()
        return answer("")
    }

    private fun sessionOf(step: ScreenStep): String = when (step) {
        is ScreenStep.Read -> step.session
        is ScreenStep.Tap -> step.session
        is ScreenStep.TapAt -> step.session
        is ScreenStep.Type -> step.session
        is ScreenStep.Swipe -> step.session
        is ScreenStep.Key -> step.session
        is ScreenStep.Shot -> step.session
        is ScreenStep.FinalTap -> step.session
        else -> throw PhoneError("The phone cannot do that.")
    }

    private fun locked(): Boolean =
        getSystemService(KeyguardManager::class.java).isKeyguardLocked || !getSystemService(PowerManager::class.java).isInteractive

    // ---- reading -------------------------------------------------------------------------------------------------

    /** The window in front and the app windows above it (dialogs, menus); never the keyboard or an overlay. */
    private class Front(val app: String, val pkg: String, val nodes: List<AccessibilityNodeInfo>, val blocked: String?)

    private fun roots(): Front {
        val all = runCatching { windows }.getOrDefault(emptyList())
        val active = all.firstOrNull { it.isActive && it.type != AccessibilityWindowInfo.TYPE_INPUT_METHOD && it.type != AccessibilityWindowInfo.TYPE_ACCESSIBILITY_OVERLAY }
        val shown = if (active == null) emptyList() else all
            .filter { it.id == active.id || (it.type == AccessibilityWindowInfo.TYPE_APPLICATION && it.layer > active.layer) }
            .sortedBy { it.layer }
        val nodes = shown.mapNotNull { it.root }.ifEmpty { listOfNotNull(rootInActiveWindow) }
        if (nodes.isEmpty()) throw PhoneError("Nothing on the screen can be read right now: try again in a moment.")
        val pkg = nodes.first().packageName?.toString().orEmpty()
        val blocked = nodes.map { it.packageName?.toString().orEmpty() }.distinct()
            .firstNotNullOfOrNull { p -> appName(p).takeIf { Safety.isBlocked(p, it, packageName) } }
        return Front(appName(pkg), pkg, nodes, blocked)
    }

    private fun appName(pkg: String): String = runCatching {
        @Suppress("DEPRECATION")
        packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
    }.getOrDefault(pkg)

    /** The list after an action, or at the start: a blocked app in front is named, and nothing about it is read. */
    private fun answer(query: String): JsonObject {
        val front = roots()
        if (front.blocked == null) return read(query, front)
        forget()
        return buildJsonObject {
            put("app", front.blocked)
            put("package", front.pkg)
            put("screen", blockedText(front.blocked) + " Press Home (screen_key) or open another app (open_app).")
        }
    }

    private fun read(query: String, front: Front): JsonObject {
        val keep = mutableListOf<AccessibilityNodeInfo>()
        val depth = mutableListOf<Int>()
        val kids = front.nodes.mapNotNull { convert(it, keep, depth, 0) }
        val (w, h) = realSize(this)
        val l = ScreenReader.build(front.app, front.pkg, ScreenNode(bounds = Bounds(0, 0, w, h), children = kids), query)
        list = l
        kept = keep
        depths = depth
        lastApp = front.pkg
        cut = keep.size >= MAX_NODES
        return ScreenTools.listResult(l)
    }

    /** A plain copy of a node and its visible children; `keep[key]` is the node itself. */
    private fun convert(info: AccessibilityNodeInfo, keep: MutableList<AccessibilityNodeInfo>, depth: MutableList<Int>, level: Int): ScreenNode? {
        if (!info.isVisibleToUser || keep.size >= MAX_NODES) return null
        val key = keep.size
        keep += info
        depth += level
        val kids = if (level >= MAX_DEPTH) emptyList() else (0 until info.childCount).mapNotNull { i ->
            info.getChild(i)?.let { convert(it, keep, depth, level + 1) }
        }
        return plain(info, key, kids)
    }

    private fun plain(info: AccessibilityNodeInfo, key: Int = -1, kids: List<ScreenNode> = emptyList()): ScreenNode {
        val r = Rect().also { info.getBoundsInScreen(it) }
        @Suppress("DEPRECATION")
        val checked = info.isChecked
        return ScreenNode(
            key = key, cls = info.className?.toString().orEmpty(),
            text = if (info.isShowingHintText) "" else info.text?.toString().orEmpty(),
            desc = info.contentDescription?.toString().orEmpty(), hint = info.hintText?.toString().orEmpty(),
            viewId = info.viewIdResourceName.orEmpty(), bounds = Bounds(r.left, r.top, r.right, r.bottom),
            clickable = info.isClickable, editable = info.isEditable, scrollable = info.isScrollable,
            checkable = info.isCheckable, checked = checked, enabled = info.isEnabled, password = info.isPassword,
            focused = info.isFocused, children = kids,
        )
    }

    /** The node behind a ref, if it is still on the screen and still shows what the list said. */
    private fun fresh(e: Element): AccessibilityNodeInfo {
        val info = kept.getOrNull(e.node.key)
        if (info == null || !info.refresh() || !info.isVisibleToUser) {
            throw PhoneError("There is no ${e.ref} on the screen now: read the screen again (screen_read).")
        }
        val now = convert(info, mutableListOf(), mutableListOf(), depths.getOrElse(e.node.key) { 0 })
        val same = when {
            now == null -> false
            cut -> ScreenTools.sameContent(e.node.copy(children = emptyList()), now.copy(children = emptyList()))
            else -> ScreenTools.sameContent(e.node, now)
        }
        if (!same) throw PhoneError("${e.ref} shows something else now: read the screen again (screen_read).")
        return info
    }

    // ---- actions -------------------------------------------------------------------------------------------------

    /** ACTION_CLICK on the node or its nearest clickable parent, else a tap at its centre. */
    private fun click(info: AccessibilityNodeInfo, allowFinal: Boolean) {
        var target: AccessibilityNodeInfo? = info
        while (target != null && !target.isClickable) target = target.parent
        if (target != null) {
            if (!allowFinal && target != info && Safety.isFinal(plain(target))) {
                throw PhoneError("That is inside a final button (it sends, pays, calls or deletes): press it with screen_final_tap.")
            }
            if (target.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return
        }
        val r = Rect().also { info.getBoundsInScreen(it) }
        if (bar.rect()?.contains(r.centerX(), r.centerY()) == true) {
            throw PhoneError("That is under BSM AI's bar at the top of the screen: scroll a little first (screen_swipe up).")
        }
        if (r.isEmpty || !tap(r.centerX(), r.centerY())) throw PhoneError("The phone could not tap that.")
    }

    private fun tapAt(step: ScreenStep.TapAt) {
        val last = shot?.takeIf { it.first == step.session }?.second
            ?: throw PhoneError("Tap by x and y only after a screenshot (screen_shot) in this session; otherwise tap by ref.")
        val (x, y) = last.toReal(step.x, step.y)
        val front = roots()
        val keep = mutableListOf<AccessibilityNodeInfo>()
        val (w, h) = realSize(this)
        val root = ScreenNode(bounds = Bounds(0, 0, w, h), children = front.nodes.mapNotNull { convert(it, keep, mutableListOf(), 0) })
        ScreenTools.pointRefusal(root, x, y)?.let { throw PhoneError(it) }
        if (bar.rect()?.contains(x, y) == true) throw PhoneError("That point is BSM AI's own bar at the top of the screen.")
        if (!tap(x, y)) throw PhoneError("The phone could not tap there.")
    }

    private fun type(step: ScreenStep.Type) {
        val e = step.ref?.let { ScreenTools.element(list, it) } ?: focusedField()
        ScreenTools.typeRefusal(e)?.let { throw PhoneError(it) }
        val info = fresh(e!!)
        if (info.isPassword) throw PhoneError("BSM AI never types into password, OTP or PIN fields: ask the person to type it themselves.")
        val text = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, step.text) }
        if (!info.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, text)) throw PhoneError("'${e.name}' did not take the text.")
    }

    /** The text field with the cursor, from a fresh read of the screen. */
    private fun focusedField(): Element? {
        read("", roots())
        return list?.elements?.firstOrNull { it.role == "textbox" && it.node.focused }
    }

    private fun swipe(step: ScreenStep.Swipe) {
        var target = step.ref?.let { fresh(ScreenTools.element(list, it)) } ?: largestScrollable()
        while (target != null && !target.isScrollable) target = target.parent
        if (target != null && scroll(target, step.direction)) return
        val area = target?.let { t -> Rect().also { t.getBoundsInScreen(it) } } ?: realSize(this).let { (w, h) -> Rect(0, 0, w, h) }
        val (fromX, fromY, toX, toY) = when (step.direction) {
            "down" -> listOf(0.5f, 0.7f, 0.5f, 0.3f)  // the finger moves up to show what is below
            "up" -> listOf(0.5f, 0.3f, 0.5f, 0.7f)
            "right" -> listOf(0.8f, 0.5f, 0.2f, 0.5f)
            else -> listOf(0.2f, 0.5f, 0.8f, 0.5f)
        }
        val path = Path().apply {
            moveTo(area.left + area.width() * fromX, area.top + area.height() * fromY)
            lineTo(area.left + area.width() * toX, area.top + area.height() * toY)
        }
        if (!gesture(path, 300)) throw PhoneError("The phone could not scroll there.")
    }

    /** "down" shows what is below, "right" what is to the right. */
    private fun scroll(node: AccessibilityNodeInfo, direction: String): Boolean {
        val exact = when (direction) {
            "down" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_DOWN
            "up" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_UP
            "right" -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_RIGHT
            else -> AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_LEFT
        }
        if (node.actionList.any { it.id == exact.id } && node.performAction(exact.id)) return true
        val vertical = direction == "down" || direction == "up"
        if (!vertical) return false
        val plainAction = if (direction == "down") AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
        return node.performAction(plainAction)
    }

    private fun largestScrollable(): AccessibilityNodeInfo? {
        var best: AccessibilityNodeInfo? = null
        var bestArea = 0L
        val queue = ArrayDeque(roots().nodes)
        var seen = 0
        while (queue.isNotEmpty() && seen < MAX_NODES) {
            val n = queue.removeFirst()
            seen++
            if (!n.isVisibleToUser) continue
            if (n.isScrollable) {
                val r = Rect().also { n.getBoundsInScreen(it) }
                val area = r.width().toLong() * r.height()
                if (area > bestArea) {
                    best = n
                    bestArea = area
                }
            }
            for (i in 0 until n.childCount) n.getChild(i)?.let { queue.addLast(it) }
        }
        return best
    }

    private fun key(key: GlobalKey) {
        val done = when (key) {
            GlobalKey.BACK -> performGlobalAction(GLOBAL_ACTION_BACK)
            GlobalKey.HOME -> performGlobalAction(GLOBAL_ACTION_HOME)
            GlobalKey.RECENTS -> performGlobalAction(GLOBAL_ACTION_RECENTS)
            GlobalKey.ENTER -> {
                val focus = findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
                ScreenTools.keyRefusal(key, focus?.let { plain(it) })?.let { throw PhoneError(it) }
                if (Build.VERSION.SDK_INT < 30) throw PhoneError("Enter needs Android 11: tap the search button on the screen instead.")
                focus!!.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
            }
        }
        if (!done) throw PhoneError("The phone did not press ${key.name.lowercase()}.")
    }

    private fun tap(x: Int, y: Int): Boolean = gesture(Path().apply { moveTo(x.toFloat(), y.toFloat()) }, 50)

    private fun gesture(path: Path, ms: Long): Boolean {
        val done = CountDownLatch(1)
        val completed = AtomicBoolean(false)
        val g = GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(path, 0, ms)).build()
        val callback = object : AccessibilityService.GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription) {
                completed.set(true)
                done.countDown()
            }

            override fun onCancelled(gestureDescription: GestureDescription) {
                done.countDown()
            }
        }
        if (!dispatchGesture(g, callback, main)) return false
        done.await(ms + 2_000, TimeUnit.MILLISECONDS)
        return completed.get()
    }

    /** Waits until the screen has not changed for 300 ms (at most 2 s). */
    private fun settle() {
        val start = SystemClock.uptimeMillis()
        lastChange = start
        while (true) {
            Thread.sleep(50)
            val now = SystemClock.uptimeMillis()
            if (now - lastChange >= SETTLE_MS || now - start >= SETTLE_MAX_MS) return
        }
    }

    // ---- send_whatsapp -------------------------------------------------------------------------------------------

    /**
     * Opens the chat with the text in its box, checks the box holds exactly that text, presses WhatsApp's Send and
     * checks the box is empty after. Anything else stops it and leaves the draft; nothing on the screen goes out.
     */
    private fun sendWhatsApp(step: ScreenStep.SendWhatsApp): JsonElement {
        if (locked()) throw PhoneError(LOCKED)
        val pkg = listOf(Intents.WHATSAPP, Intents.WHATSAPP_BUSINESS).firstOrNull { installed(it) }
            ?: throw PhoneError("WhatsApp is not installed on this phone.")
        val spec = Intents.whatsapp(step.number, step.text, pkg)
        val ownBar = sessions.active == null
        stopped.set(false)
        if (ownBar) bar.show()
        try {
            startActivity(Intent(spec.action, Uri.parse(spec.data.orEmpty())).setPackage(pkg).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            val chat = waitForChat(pkg, step.text)
            val send = chat.kept[chat.button.key]
            val r = Rect().also { send.getBoundsInScreen(it) }
            val pressed = send.performAction(AccessibilityNodeInfo.ACTION_CLICK) ||
                (bar.rect()?.contains(r.centerX(), r.centerY()) != true && tap(r.centerX(), r.centerY()))
            if (!pressed) throw PhoneError("WhatsApp's Send button did not respond. $DRAFT_LEFT")
            if (!boxEmptied(pkg)) {
                throw PhoneError("WhatsApp's box still holds the message after pressing Send, so it may not have gone: ask the person to check the chat.")
            }
            return buildJsonObject {
                put("status", "sent")
                put("to", step.number)
            }
        } finally {
            if (ownBar) bar.hide()
        }
    }

    @Suppress("DEPRECATION")
    private fun installed(pkg: String): Boolean = runCatching { packageManager.getPackageInfo(pkg, 0) }.isSuccess

    private class Chat(val kept: List<AccessibilityNodeInfo>, val button: ScreenNode)

    /** WhatsApp's window in front as plain nodes, or null while another app is in front. */
    private fun whatsapp(pkg: String, keep: MutableList<AccessibilityNodeInfo>): ScreenNode? {
        val front = runCatching { roots() }.getOrNull() ?: return null
        if (front.pkg != pkg) return null
        val (w, h) = realSize(this)
        return ScreenNode(bounds = Bounds(0, 0, w, h), children = front.nodes.mapNotNull { convert(it, keep, mutableListOf(), 0) })
    }

    /** Polls every 250 ms, up to 8 s, for the chat with exactly `text` in its box and an enabled Send button. */
    private fun waitForChat(pkg: String, text: String): Chat {
        val deadline = SystemClock.uptimeMillis() + SEND_WAIT_MS
        var seen = "WhatsApp did not open the chat."
        while (true) {
            if (stopped.get()) throw PhoneError("The person pressed Stop on the phone; the message was not sent.")
            val keep = mutableListOf<AccessibilityNodeInfo>()
            val root = whatsapp(pkg, keep)
            if (root != null) {
                val box = WhatsAppSend.box(root)
                val button = WhatsAppSend.button(root)
                seen = when {
                    box == null -> "WhatsApp opened, but not a chat with a message box (is the number on WhatsApp?)."
                    !WhatsAppSend.sameText(box.text, text) -> "WhatsApp's message box holds different text from the message."
                    button == null -> "WhatsApp's Send button was not found."
                    else -> return Chat(keep, button)
                }
            }
            if (SystemClock.uptimeMillis() > deadline) throw PhoneError("$seen $DRAFT_LEFT")
            Thread.sleep(250)
        }
    }

    /** True once WhatsApp's box is empty (the message went), within 2 s. */
    private fun boxEmptied(pkg: String): Boolean {
        val deadline = SystemClock.uptimeMillis() + SETTLE_MAX_MS
        while (SystemClock.uptimeMillis() <= deadline) {
            Thread.sleep(250)
            val root = whatsapp(pkg, mutableListOf()) ?: continue
            val box = WhatsAppSend.box(root) ?: return true
            if (box.text.isBlank()) return true
        }
        return false
    }

    // ---- screenshots ---------------------------------------------------------------------------------------------

    private fun screenshot(session: String): JsonElement {
        if (Build.VERSION.SDK_INT < 30) throw PhoneError("Screenshots need Android 11; use screen_read.")
        val full = capture()
        if (allBlack(full)) throw PhoneError(PROTECTED)
        val scale = Scale(full.width, full.height)
        val image = Bitmap.createScaledBitmap(full, scale.shotW, scale.shotH, true)
        val thumbH = (scale.shotH * THUMB_W.toDouble() / scale.shotW).roundToInt().coerceAtLeast(1)
        val thumb = Bitmap.createScaledBitmap(image, THUMB_W, thumbH, true)
        shot = session to scale
        return buildJsonObject {
            put("image", jpeg(image, 70))
            put("thumb", jpeg(thumb, 50))
            put("width", scale.shotW)
            put("height", scale.shotH)
        }
    }

    @RequiresApi(30)
    private fun capture(): Bitmap {
        val done = CountDownLatch(1)
        val result = AtomicReference<AccessibilityService.ScreenshotResult?>(null)
        val code = AtomicInteger(0)
        takeScreenshot(Display.DEFAULT_DISPLAY, mainExecutor, object : AccessibilityService.TakeScreenshotCallback {
            override fun onSuccess(screenshot: AccessibilityService.ScreenshotResult) {
                result.set(screenshot)
                done.countDown()
            }

            override fun onFailure(errorCode: Int) {
                code.set(errorCode)
                done.countDown()
            }
        })
        if (!done.await(5, TimeUnit.SECONDS)) throw PhoneError("The phone did not take the screenshot in time.")
        val taken = result.get() ?: throw PhoneError(
            when (code.get()) {
                AccessibilityService.ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT -> "Screenshots need a second between them: try again."
                AccessibilityService.ERROR_TAKE_SCREENSHOT_SECURE_WINDOW -> PROTECTED
                else -> "The phone could not take a screenshot (error ${code.get()}); use screen_read."
            },
        )
        val buffer = taken.hardwareBuffer
        try {
            val hardware = Bitmap.wrapHardwareBuffer(buffer, taken.colorSpace) ?: throw PhoneError("The phone could not read its screenshot.")
            return hardware.copy(Bitmap.Config.ARGB_8888, false)
        } finally {
            buffer.close()
        }
    }

    /** A protected window (FLAG_SECURE) comes out pure black on Android 11-13; the bars at the edges are skipped. */
    private fun allBlack(b: Bitmap): Boolean {
        for (i in 1 until 32) for (j in 4 until 28) {
            val p = b.getPixel(b.width * i / 32, b.height * j / 32)
            if ((p shr 16 and 0xff) + (p shr 8 and 0xff) + (p and 0xff) > 8) return false
        }
        return true
    }

    private fun jpeg(b: Bitmap, quality: Int): String = ByteArrayOutputStream().use { out ->
        b.compress(Bitmap.CompressFormat.JPEG, quality, out)
        Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    companion object {
        private const val MAX_NODES = 2000
        private const val MAX_DEPTH = 60
        private const val SETTLE_MS = 300L
        private const val SETTLE_MAX_MS = 2_000L
        private const val THUMB_W = 360
        private const val SEND_WAIT_MS = 8_000L
        private const val DRAFT_LEFT = "Nothing was sent; any draft is left in WhatsApp for the person."
        const val LOCKED = "The phone is locked. Ask the person to unlock it."
        const val OFF = "Accessibility is off for BSM AI on this phone. Ask the person to turn it on in BSM AI's setup screen."
        private const val PROTECTED = "This app blocks screenshots; use screen_read."

        /** The running service, while Android has it bound (Accessibility on for BSM AI). */
        @Volatile var instance: ScreenService? = null
            private set

        /** Told (on the main thread) when the service starts or stops, so the phone's hello can follow. */
        val listeners = CopyOnWriteArraySet<() -> Unit>()

        fun on(context: Context): Boolean = instance != null && enabled(context)

        private fun enabled(context: Context): Boolean {
            val names = Settings.Secure.getString(context.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
            val me = ComponentName(context, ScreenService::class.java)
            return names.split(':').any { ComponentName.unflattenFromString(it) == me }
        }

        private fun blockedText(app: String) = "$app is open; BSM AI does not read or use it."

        private fun ok(): JsonElement = buildJsonObject { put("status", "ok") }

        /** The screen's real size in pixels, in the current rotation. */
        fun realSize(context: Context): Pair<Int, Int> {
            val wm = context.getSystemService(WindowManager::class.java)
            if (Build.VERSION.SDK_INT >= 30) return wm.maximumWindowMetrics.bounds.let { it.width() to it.height() }
            val m = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(m)
            return m.widthPixels to m.heightPixels
        }

        /** The screenshot size the hello reports (long side at most 1280). */
        fun shotSize(context: Context): Pair<Int, Int> = realSize(context).let { (w, h) -> Scale(w, h).let { it.shotW to it.shotH } }
    }
}
