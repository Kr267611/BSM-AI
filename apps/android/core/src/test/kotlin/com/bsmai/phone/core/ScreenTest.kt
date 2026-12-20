package com.bsmai.phone.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

private fun b(l: Int, t: Int, r: Int = l + 100, bt: Int = t + 50) = Bounds(l, t, r, bt)

private fun n(
    cls: String = "android.widget.TextView", text: String = "", desc: String = "", hint: String = "", id: String = "",
    at: Bounds = b(0, 0), click: Boolean = false, edit: Boolean = false, scroll: Boolean = false,
    password: Boolean = false, kids: List<ScreenNode> = emptyList(),
) = ScreenNode(cls = cls, text = text, desc = desc, hint = hint, viewId = id, bounds = at, clickable = click,
    editable = edit, scrollable = scroll, password = password, children = kids)

private val chat = n(
    "android.widget.FrameLayout", at = Bounds(0, 0, 1080, 2400), kids = listOf(
        n(text = "Ramesh Bhai", at = b(100, 50)),
        n("androidx.recyclerview.widget.RecyclerView", at = Bounds(0, 200, 1080, 2000), scroll = true,
            kids = listOf(n(text = "hello", at = b(50, 300)))),
        n("android.widget.EditText", text = "hi", hint = "Message", id = "com.whatsapp:id/entry",
            at = Bounds(50, 2100, 900, 2200), edit = true),
        n("android.widget.ImageButton", desc = "Send", id = "com.whatsapp:id/send", at = Bounds(950, 2100, 1050, 2200),
            click = true),
    ),
)

class ScreenReaderTest {
    @Test fun `a whatsapp chat reads as a short list`() = assertEquals(
        "WhatsApp (com.whatsapp)\n" +
            "e1 text \"Ramesh Bhai\"\n" +
            "e2 list\n" +
            "e3 text \"hello\"\n" +
            "e4 textbox \"Message\" = \"hi\"\n" +
            "e5 button \"Send\" [final]",
        ScreenReader.build("WhatsApp", "com.whatsapp", chat).text(),
    )

    @Test fun `a clickable row takes its children's text`() {
        val row = n("android.widget.LinearLayout", at = b(0, 100, 1080, 250), click = true, kids = listOf(
            n(text = "Ramesh Bhai", at = b(150, 110)), n(text = "hi there", at = b(150, 170))))
        val list = ScreenReader.build("WhatsApp", "com.whatsapp", n("android.widget.FrameLayout", at = Bounds(0, 0, 1080, 2400), kids = listOf(row)))
        assertEquals(listOf("e1 button \"Ramesh Bhai · hi there\""), list.text().lines().drop(1))
        assertEquals(row, list.find("e1")?.node)
    }

    @Test fun `secret fields never show their value`() {
        val pin = n("android.widget.EditText", text = "1234", hint = "PIN", at = b(0, 100), edit = true, password = true)
        val text = ScreenReader.build("Bank", "x.y", n("android.widget.FrameLayout", at = Bounds(0, 0, 1080, 2400), kids = listOf(pin))).text()
        assertTrue("e1 textbox \"PIN\" [secret]" in text, text)
        assertFalse("1234" in text)
    }

    @Test fun `query keeps only matching elements but keeps refs`() {
        val list = ScreenReader.build("WhatsApp", "com.whatsapp", chat, query = "send")
        assertEquals("WhatsApp (com.whatsapp)\ne5 button \"Send\" [final]", list.text())
        assertEquals("Ramesh Bhai", list.find("e1")?.name)  // refs stay those of the whole screen
    }

    @Test fun `long screens are cut with a note`() {
        val many = (0 until 400).map { n(text = "item $it", at = b(0, it * 10)) }
        val list = ScreenReader.build("Shop", "x.shop", n("android.widget.FrameLayout", at = Bounds(0, 0, 1080, 4000), kids = many))
        assertEquals(150, list.shown.size)
        assertTrue(list.truncated)
        assertEquals("(more on screen: scroll, or read with a query)", list.text().lines().last())
    }

    @Test fun `long names are clipped`() {
        val long = n(text = "x".repeat(300), at = b(0, 10))
        val text = ScreenReader.build("A", "a.b", n("android.widget.FrameLayout", at = Bounds(0, 0, 1080, 2400), kids = listOf(long))).text()
        assertTrue(text.lines()[1].length <= 100, text)
    }

    @Test fun `invisible nodes are skipped`() {
        val hidden = n(text = "hidden", at = Bounds(0, 0, 0, 0))
        val text = ScreenReader.build("A", "a.b", n("android.widget.FrameLayout", at = Bounds(0, 0, 1080, 2400), kids = listOf(hidden))).text()
        assertFalse("hidden" in text)
    }
}

class SafetyTest {
    @Test fun `final words in short labels`() {
        listOf("Send", "Pay ₹500", "Place order", "Confirm and pay", "भेजें", "Bhejo").forEach {
            assertTrue(Safety.isFinalName(it), it)
        }
        assertTrue(Safety.isFinalName("", "com.whatsapp:id/send"))
        assertTrue(Safety.isFinal(n(desc = "Send", click = true)))
    }

    @Test fun `long text with a final word is not final`() =
        assertFalse(Safety.isFinalName("Ramesh: please send the sample tomorrow morning"))

    @Test fun `orders tab is not final`() = listOf("Orders", "Sender", "Payroll", "Chats", "").forEach {
        assertFalse(Safety.isFinalName(it), it)
    }

    @Test fun `secret by hint id or flag`() {
        assertTrue(Safety.isSecret(n(hint = "Enter OTP", edit = true)))
        assertTrue(Safety.isSecret(n(id = "com.bank:id/mpin_input", edit = true)))
        assertTrue(Safety.isSecret(n(password = true, edit = true)))
        assertFalse(Safety.isSecret(n(hint = "Message", id = "com.whatsapp:id/entry", edit = true)))
        assertFalse(Safety.isSecret(n(hint = "Pinned chats", edit = true)))
    }

    @Test fun `search fields are known`() {
        assertTrue(Safety.isSearchField(n(hint = "Search", edit = true)))
        assertTrue(Safety.isSearchField(n(id = "com.meesho.supply:id/search_input", edit = true)))
        assertFalse(Safety.isSearchField(n(hint = "Message", edit = true)))
    }

    @Test fun `bank upi wallet settings and own app are blocked`() {
        val own = "com.bsmai.phone"
        listOf(
            "com.android.settings" to "Settings", "com.phonepe.app" to "PhonePe", "net.one97.paytm" to "Paytm",
            "com.google.android.apps.nbu.paisa.user" to "Google Pay", "in.org.npci.upiapp" to "BHIM",
            "com.csam.icici.bank.imobile" to "iMobile", "com.example.wallet" to "Wallet", "x.y" to "PayPal",
            "com.bankofbaroda.mconnect" to "bob World", own to "BSM AI",
        ).forEach { (pkg, name) -> assertTrue(Safety.isBlocked(pkg, name, own), pkg) }
        listOf("com.meesho.supply" to "Meesho", "in.amazon.mShop.android.shopping" to "Amazon Shopping",
            "com.whatsapp" to "WhatsApp", "com.example.payroll" to "Payroll").forEach { (pkg, name) ->
            assertFalse(Safety.isBlocked(pkg, name, own), pkg)
        }
    }
}
