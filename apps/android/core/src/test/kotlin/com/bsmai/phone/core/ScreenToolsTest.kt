package com.bsmai.phone.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

private fun args(vararg pairs: Pair<String, Any>) = JsonObject(pairs.associate { (k, v) ->
    k to (if (v is Number) JsonPrimitive(v) else JsonPrimitive(v.toString()))
})

private fun node(cls: String = "android.widget.TextView", text: String = "", desc: String = "", hint: String = "",
                 id: String = "", top: Int = 0, click: Boolean = false, edit: Boolean = false, password: Boolean = false,
                 kids: List<ScreenNode> = emptyList()) =
    ScreenNode(cls = cls, text = text, desc = desc, hint = hint, viewId = id, bounds = Bounds(0, top, 100, top + 50),
        clickable = click, editable = edit, password = password, children = kids)

private fun screen(vararg kids: ScreenNode) =
    ScreenNode(cls = "android.widget.FrameLayout", bounds = Bounds(0, 0, 1080, 2400), children = kids.toList())

private val box = node("android.widget.EditText", text = "hi", hint = "Message", id = "com.whatsapp:id/entry", top = 2100, edit = true)
private val send = node("android.widget.ImageButton", desc = "Send", id = "com.whatsapp:id/send", top = 2200, click = true)
private val chat = ScreenReader.build("WhatsApp", "com.whatsapp", screen(node(text = "Ramesh Bhai", top = 50), box, send))

class ScreenToolsTest {
    @Test fun `screen calls become steps`() {
        assertEquals(ScreenStep.Tap("s1", "e3"), ScreenTools.plan("screen_tap", args("session" to "s1", "ref" to "e3")))
        assertEquals(ScreenStep.TapAt("s1", 10, 20), ScreenTools.plan("screen_tap", args("session" to "s1", "x" to 10, "y" to 20)))
        assertEquals(ScreenStep.Key("s1", GlobalKey.RECENTS), ScreenTools.plan("screen_key", args("session" to "s1", "key" to "Recents")))
        assertEquals(ScreenStep.Swipe("s1", "down", null), ScreenTools.plan("screen_swipe", args("session" to "s1", "direction" to "down")))
        assertEquals(ScreenStep.Type("s1", null, "hi"), ScreenTools.plan("screen_type", args("session" to "s1", "text" to "hi")))
        assertEquals(ScreenStep.Read("s1", "send"), ScreenTools.plan("screen_read", args("session" to "s1", "query" to "send")))
        assertEquals(ScreenStep.FinalTap("s1", "e3", "Send"),
            ScreenTools.plan("screen_final_tap", args("session" to "s1", "ref" to "e3", "button_text" to "Send")))
        assertEquals(ScreenStep.Ask("s1", ""), ScreenTools.plan("screen_ask", args("session" to "s1", "text" to "")))
        assertEquals(ScreenStep.SendWhatsApp("919876543210", "hi"),
            ScreenTools.plan("send_whatsapp", args("number" to "98765 43210", "text" to "hi")))
    }

    @Test fun `bad screen calls are refused with a message`() {
        listOf(
            "screen_read" to args(),
            "screen_swipe" to args("session" to "s1", "direction" to "sideways"),
            "screen_key" to args("session" to "s1", "key" to "Volume"),
            "screen_tap" to args("session" to "s1"),
            "screen_final_tap" to args("session" to "s1", "ref" to "e3"),
            "send_whatsapp" to args("number" to "12", "text" to "hi"),
            "send_whatsapp" to args("number" to "98765 43210", "text" to " "),
            "screen_wipe" to args("session" to "s1"),
        ).forEach { (tool, a) -> assertFailsWith<PhoneError>("$tool $a") { ScreenTools.plan(tool, a) } }
    }

    @Test fun `a final button cannot be tapped plainly`() {
        assertTrue(ScreenTools.tapRefusal(chat.find("e3")!!)!!.contains("screen_final_tap"))
        assertNull(ScreenTools.tapRefusal(chat.find("e1")!!))
    }

    @Test fun `secret fields cannot be typed into`() {
        val pin = ScreenReader.build("A", "a.b", screen(node("android.widget.EditText", hint = "PIN", edit = true, password = true)))
        assertTrue(ScreenTools.typeRefusal(pin.find("e1"))!!.contains("password"))
        assertNull(ScreenTools.typeRefusal(chat.find("e2")))
        assertNotNull(ScreenTools.typeRefusal(chat.find("e1")))  // not a text field
        assertNotNull(ScreenTools.typeRefusal(null))  // nothing focused
    }

    @Test fun `enter only in a search field`() {
        assertNotNull(ScreenTools.keyRefusal(GlobalKey.ENTER, box))
        assertNotNull(ScreenTools.keyRefusal(GlobalKey.ENTER, null))
        assertNull(ScreenTools.keyRefusal(GlobalKey.ENTER, node(hint = "Search", edit = true)))
        assertNull(ScreenTools.keyRefusal(GlobalKey.BACK, null))
    }

    @Test fun `final tap checks the button text is still there`() {
        assertNull(ScreenTools.finalTapRefusal(chat.find("e3"), "Send"))
        assertNull(ScreenTools.finalTapRefusal(chat.find("e3"), "send"))
        assertTrue(ScreenTools.finalTapRefusal(chat.find("e3"), "Pay")!!.contains("Send"))
        assertTrue(ScreenTools.finalTapRefusal(null, "Send")!!.contains("screen_read"))
    }

    @Test fun `refs from an older list are refused`() {
        val newer = ScreenReader.build("WhatsApp", "com.whatsapp", screen(node(text = "Chats", top = 50)))
        val e = assertFailsWith<PhoneError> { ScreenTools.element(newer, "e3") }
        assertTrue(e.message!!.contains("read the screen again"))
        assertFailsWith<PhoneError> { ScreenTools.element(null, "e1") }
        assertEquals("Chats", ScreenTools.element(newer, "e1").name)
    }

    @Test fun `a ref whose view now shows another row is refused`() {
        val row = node(cls = "android.widget.LinearLayout", top = 300, click = true, kids = listOf(node(text = "Ramesh Bhai", top = 300)))
        assertTrue(ScreenTools.sameContent(row, row.copy(bounds = Bounds(0, 340, 100, 390))))
        val recycled = row.copy(children = listOf(node(text = "Suresh Traders", top = 300)))
        assertFalse(ScreenTools.sameContent(row, recycled))
        assertFalse(ScreenTools.sameContent(send, send.copy(desc = "Voice message")))
    }

    @Test fun `a screenshot point on a final button or a secret field is refused`() {
        val pin = node("android.widget.EditText", hint = "Enter PIN", top = 600, edit = true)
        val root = screen(node(text = "Ramesh Bhai", top = 50), box, send, pin)
        assertNotNull(ScreenTools.pointRefusal(root, 50, 2225)).let { assertTrue("screen_final_tap" in it) }
        assertNotNull(ScreenTools.pointRefusal(root, 50, 625)).let { assertTrue("never types" in it || "PIN" in it) }
        assertNull(ScreenTools.pointRefusal(root, 50, 75))
        assertNull(ScreenTools.pointRefusal(root, 500, 1000))
        val icon = node("android.widget.ImageView", top = 2200)
        val sendWithIcon = node("android.widget.FrameLayout", desc = "Send", top = 2200, click = true, kids = listOf(icon))
        assertNotNull(ScreenTools.pointRefusal(screen(sendWithIcon), 50, 2225))
    }

    @Test fun `after the person answers a card in BSM AI the session's app comes back`() {
        val own = "com.bsmai.phone"
        assertEquals("com.whatsapp", ScreenTools.returnTo(own, own, "com.whatsapp"))
        assertNull(ScreenTools.returnTo("com.whatsapp", own, "com.whatsapp"))
        assertNull(ScreenTools.returnTo(own, own, null))
        assertNull(ScreenTools.returnTo(own, own, own))
    }

    @Test fun `sessions start stop end and go idle`() {
        var now = 0L
        val s = Sessions { now }
        assertFailsWith<PhoneError> { s.check("a") }
        s.start("a")
        s.check("a")
        assertEquals("a", s.active)
        s.stop()
        assertTrue(assertFailsWith<PhoneError> { s.check("a") }.message!!.contains("Stop"))
        s.start("b")
        now += 60_000
        s.check("b")  // an action keeps it alive
        now += 121_000
        assertTrue(s.idle())
        assertFailsWith<PhoneError> { s.check("b") }
        assertNull(s.active)
        s.start("c")
        s.end("other")
        assertEquals("c", s.active)
        s.end("c")
        assertNull(s.active)
    }

    @Test fun `screenshots fit 1280 and taps map back`() {
        val s = Scale(1080, 2400)
        assertEquals(576 to 1280, s.shotW to s.shotH)
        assertEquals(540 to 1200, s.toReal(288, 640))
        assertEquals(1079 to 2399, s.toReal(5000, 5000))
        assertEquals(0 to 0, s.toReal(-5, -5))
        assertEquals(720 to 1280, Scale(720, 1280).let { it.shotW to it.shotH })  // small screens are not enlarged
    }

    @Test fun `whatsapp send button and box are found`() {
        val root = screen(node(text = "Ramesh Bhai"), box, send)
        assertEquals(send, WhatsAppSend.button(root))
        assertEquals(box, WhatsAppSend.box(root))
        assertNull(WhatsAppSend.button(screen(node(text = "Chats"))))
        assertTrue(WhatsAppSend.sameText(" hi  there\n", "hi there"))
        assertFalse(WhatsAppSend.sameText("hi", "hello"))
        val other = node("android.widget.ImageButton", desc = "Send", top = 10, click = true)
        assertEquals(other, WhatsAppSend.button(screen(other)))
    }

    @Test fun `a list result carries the app and the screen text`() {
        val r = ScreenTools.listResult(chat)
        assertEquals("WhatsApp", r["app"]!!.jsonPrimitive.content)
        assertEquals("com.whatsapp", r["package"]!!.jsonPrimitive.content)
        assertEquals(chat.text(), r["screen"]!!.jsonPrimitive.content)
    }

    @Test fun `hello lists screen tools only with accessibility on`() {
        val off = Json.parseToJsonElement(Protocol.hello("Ramesh's phone", "0.2.0")).jsonObject
        val offTools = off["tools"]!!.jsonArray.map { it.jsonObject["name"]!!.jsonPrimitive.content }
        assertTrue(offTools.none { it.startsWith("screen_") || it == "send_whatsapp" })
        assertNull(off["screen"])
        val on = Json.parseToJsonElement(Protocol.hello("Ramesh's phone", "0.2.0", 576 to 1280)).jsonObject
        val onTools = on["tools"]!!.jsonArray.map { it.jsonObject["name"]!!.jsonPrimitive.content }
        assertTrue(listOf("send_whatsapp", "screen_start", "screen_read", "screen_tap", "screen_type", "screen_swipe",
            "screen_key", "screen_shot", "screen_final_tap").all { it in onTools })
        assertEquals(576, on["screen"]!!.jsonObject["width"]!!.jsonPrimitive.content.toInt())
        assertEquals(1280, on["screen"]!!.jsonObject["height"]!!.jsonPrimitive.content.toInt())
    }
}
