package com.bsmai.phone.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.put
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

enum class GlobalKey { BACK, HOME, RECENTS, ENTER }

/** What the Accessibility service should do for one screen call (or send_whatsapp). */
sealed interface ScreenStep {
    data class Start(val session: String) : ScreenStep
    data class End(val session: String) : ScreenStep
    data class Ask(val session: String, val text: String) : ScreenStep
    data class Read(val session: String, val query: String) : ScreenStep
    data class Tap(val session: String, val ref: String) : ScreenStep
    data class TapAt(val session: String, val x: Int, val y: Int) : ScreenStep
    data class Type(val session: String, val ref: String?, val text: String) : ScreenStep
    data class Swipe(val session: String, val direction: String, val ref: String?) : ScreenStep
    data class Key(val session: String, val key: GlobalKey) : ScreenStep
    data class Shot(val session: String) : ScreenStep
    data class FinalTap(val session: String, val ref: String, val buttonText: String) : ScreenStep
    data class SendWhatsApp(val number: String, val text: String) : ScreenStep
}

object ScreenTools {
    val NAMES = setOf(
        "screen_start", "screen_end", "screen_ask", "screen_read", "screen_tap", "screen_type", "screen_swipe",
        "screen_key", "screen_shot", "screen_final_tap", "send_whatsapp",
    )
    private val REF = Regex("e\\d{1,5}")
    private val DIRECTIONS = setOf("up", "down", "left", "right")
    private const val MAX_TEXT = 2000

    private fun text(args: JsonObject, key: String): String? = (args[key] as? JsonPrimitive)?.contentOrNull
    private fun int(args: JsonObject, key: String): Int? = (args[key] as? JsonPrimitive)?.let { it.intOrNull ?: it.contentOrNull?.toIntOrNull() }

    private fun session(args: JsonObject) =
        text(args, "session")?.trim()?.takeIf { it.isNotEmpty() } ?: throw PhoneError("No screen session: run screen_start first.")

    private fun ref(args: JsonObject): String? = text(args, "ref")?.trim()?.takeIf { it.isNotEmpty() }?.also {
        if (!REF.matches(it)) throw PhoneError("'$it' is not a ref: use one like e7 from the latest list.")
    }

    private fun key(name: String): GlobalKey = when (name.trim().lowercase()) {
        "back" -> GlobalKey.BACK
        "home" -> GlobalKey.HOME
        "recents", "recent", "recent apps" -> GlobalKey.RECENTS
        "enter" -> GlobalKey.ENTER
        else -> throw PhoneError("Keys: Back, Home, Recents, Enter.")
    }

    /** Throws PhoneError with a message for the AI when the call cannot be done. */
    fun plan(tool: String, args: JsonObject): ScreenStep {
        if (tool == "send_whatsapp") {
            val raw = text(args, "number")?.trim().orEmpty()
            val number = PhoneNumbers.clean(raw) ?: throw PhoneError("'$raw' is not a phone number.")
            val message = text(args, "text")?.trim().orEmpty().ifEmpty { throw PhoneError("'text' is missing.") }
            return ScreenStep.SendWhatsApp(number, message.take(MAX_TEXT))
        }
        if (tool !in NAMES) throw PhoneError("'$tool' is not allowed on this phone.")
        val s = session(args)
        return when (tool) {
            "screen_start" -> ScreenStep.Start(s)
            "screen_end" -> ScreenStep.End(s)
            "screen_ask" -> ScreenStep.Ask(s, text(args, "text").orEmpty().take(300))
            "screen_read" -> ScreenStep.Read(s, text(args, "query").orEmpty().trim().take(100))
            "screen_tap" -> {
                val r = ref(args)
                val x = int(args, "x")
                val y = int(args, "y")
                when {
                    r != null -> ScreenStep.Tap(s, r)
                    x != null && y != null -> ScreenStep.TapAt(s, x, y)
                    else -> throw PhoneError("Give 'ref' (like e7, from the latest list) or 'x' and 'y' from the latest screenshot.")
                }
            }
            "screen_type" -> ScreenStep.Type(s, ref(args), (text(args, "text") ?: throw PhoneError("'text' is missing.")).take(MAX_TEXT))
            "screen_swipe" -> {
                val d = text(args, "direction")?.trim()?.lowercase().orEmpty()
                if (d !in DIRECTIONS) throw PhoneError("'direction' is up, down, left or right.")
                ScreenStep.Swipe(s, d, ref(args))
            }
            "screen_key" -> ScreenStep.Key(s, key(text(args, "key").orEmpty()))
            "screen_shot" -> ScreenStep.Shot(s)
            "screen_final_tap" -> {
                val r = ref(args) ?: throw PhoneError("'ref' is missing.")
                val label = text(args, "button_text")?.trim().orEmpty().ifEmpty { throw PhoneError("'button_text' is missing.") }
                ScreenStep.FinalTap(s, r, label.take(100))
            }
            else -> throw PhoneError("'$tool' is not allowed on this phone.")
        }
    }

    /** The element with this ref in the phone's latest list. */
    fun element(list: ScreenList?, ref: String): Element =
        list?.find(ref) ?: throw PhoneError("There is no $ref on the screen now: read the screen again (screen_read).")

    fun tapRefusal(e: Element): String? =
        if ("final" in e.flags || Safety.isFinal(e.node)) {
            "'${e.name}' is a final button (it sends, pays, calls or deletes): press it with screen_final_tap, which asks the person first."
        } else null

    fun typeRefusal(e: Element?): String? = when {
        e == null -> "No text field has the cursor: give 'ref' of the field."
        e.role != "textbox" -> "'${e.name}' is not a text field."
        "secret" in e.flags || Safety.isSecret(e.node) ->
            "BSM AI never types into password, OTP or PIN fields: ask the person to type it themselves."
        else -> null
    }

    fun keyRefusal(key: GlobalKey, focused: ScreenNode?): String? =
        if (key == GlobalKey.ENTER && (focused == null || !Safety.isSearchField(focused))) {
            "Enter only in a search box: to send or submit, press the button with screen_final_tap."
        } else null

    private fun norm(s: String) = s.replace(Regex("\\s+"), " ").trim().lowercase()

    fun finalTapRefusal(e: Element?, buttonText: String): String? = when {
        e == null -> "That button is not on the screen any more: read the screen again (screen_read)."
        norm(buttonText).isEmpty() -> "'button_text' is missing."
        norm(buttonText) !in norm(e.name) -> "The button is now '${e.name}', not '$buttonText': read the screen again (screen_read)."
        else -> null
    }

    /** What a view shows: a field's own text may change (typing) and a list's rows may change (scrolling). */
    private fun content(n: ScreenNode): List<String> = buildList {
        add(n.cls)
        add(n.viewId)
        add(n.desc)
        if (!n.editable) add(n.text)
        if (!n.scrollable) n.children.forEach { addAll(content(it)) }
    }

    /** False when the view behind a ref now shows something else, like a list row reused for another chat. */
    fun sameContent(old: ScreenNode, now: ScreenNode): Boolean = content(old) == content(now)

    /** Why a tap at a screenshot point is refused: a final button or a secret field is under it. */
    fun pointRefusal(root: ScreenNode, x: Int, y: Int): String? {
        val path = generateSequence(root) { n -> n.children.lastOrNull { !it.bounds.isEmpty && it.bounds.contains(x, y) } }.toList()
        path.firstOrNull { Safety.isFinal(it) }?.let {
            val name = it.text.ifBlank { it.desc }.trim()
            return "That point is on '$name', a final button (it sends, pays, calls or deletes): press it with " +
                "screen_final_tap, which asks the person first."
        }
        if (path.any { (it.editable || it.password) && Safety.isSecret(it) }) {
            return "BSM AI never types into or taps password, OTP or PIN fields: ask the person to do it themselves."
        }
        return null
    }

    /**
     * The app to bring back before a screen action: BSM AI itself is in front (the person opened it to answer a card)
     * and the session was using another app. Null when nothing needs to come back.
     */
    fun returnTo(frontPkg: String, ownPkg: String, lastApp: String?): String? =
        lastApp?.takeIf { frontPkg == ownPkg && it.isNotBlank() && it != ownPkg }

    fun listResult(list: ScreenList): JsonObject = buildJsonObject {
        put("app", list.app)
        put("package", list.pkg)
        put("screen", list.text())
    }
}

/** The one screen session at a time (from screen_start until screen_end, Stop or 2 minutes without an action). */
class Sessions(private val now: () -> Long) {
    var active: String? = null
        private set
    private var stopped: String? = null
    private var last = 0L

    @Synchronized fun start(id: String) {
        active = id
        stopped = null
        last = now()
    }

    @Synchronized fun end(id: String) {
        if (active == id) active = null
    }

    /** The person pressed Stop on the bar. */
    @Synchronized fun stop() {
        stopped = active
        active = null
    }

    @Synchronized fun touch(id: String) {
        if (active == id) last = now()
    }

    @Synchronized fun idle(): Boolean = active != null && now() - last > IDLE_MS

    /** Throws PhoneError unless `id` is the running session; an allowed call keeps it alive. */
    @Synchronized fun check(id: String) {
        if (id == stopped) throw PhoneError(STOPPED)
        if (active != id) throw PhoneError(NOT_RUNNING)
        if (now() - last > IDLE_MS) {
            active = null
            throw PhoneError(NOT_RUNNING)
        }
        last = now()
    }

    companion object {
        const val IDLE_MS = 120_000L
        const val STOPPED = "The person pressed Stop on the phone. Stop now and tell them what was done."
        const val NOT_RUNNING = "Screen control on the phone has ended (after 2 minutes without an action, or the answer " +
            "finished). Run screen_start again if the person still wants it."
    }
}

/** Screenshots are at most `maxLong` pixels on the long side; points on them map back to real pixels. */
data class Scale(val realW: Int, val realH: Int, val maxLong: Int = 1280) {
    private val factor: Double = min(1.0, maxLong.toDouble() / max(realW, realH).coerceAtLeast(1))
    val shotW: Int = (realW * factor).roundToInt()
    val shotH: Int = (realH * factor).roundToInt()

    fun toReal(x: Int, y: Int): Pair<Int, Int> =
        (x / factor).roundToInt().coerceIn(0, realW - 1) to (y / factor).roundToInt().coerceIn(0, realH - 1)
}

/** Finding WhatsApp's message box and Send button, for send_whatsapp. */
object WhatsAppSend {
    private fun all(n: ScreenNode): Sequence<ScreenNode> = sequenceOf(n) + n.children.asSequence().flatMap { all(it) }

    fun box(root: ScreenNode): ScreenNode? =
        all(root).firstOrNull { it.editable && it.viewId.endsWith(":id/entry") } ?: all(root).firstOrNull { it.editable }

    fun button(root: ScreenNode): ScreenNode? =
        all(root).firstOrNull { it.enabled && (it.viewId.endsWith(":id/send") || it.desc.trim().equals("Send", ignoreCase = true)) }

    fun sameText(a: String, b: String): Boolean =
        a.replace(Regex("\\s+"), " ").trim() == b.replace(Regex("\\s+"), " ").trim()
}
