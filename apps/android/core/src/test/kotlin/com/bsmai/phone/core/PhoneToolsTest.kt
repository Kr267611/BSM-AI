package com.bsmai.phone.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertIs
import kotlin.test.assertNull
import kotlin.test.assertTrue

private fun obj(vararg pairs: Pair<String, String>) = JsonObject(pairs.associate { it.first to JsonPrimitive(it.second) })

class PhoneNumbersTest {
    @Test fun `indian numbers all become the same`() =
        listOf("+91 98765-43210", "098765 43210", "9876543210", "919876543210", "0091 98765 43210")
            .forEach { assertEquals("919876543210", PhoneNumbers.clean(it), it) }

    @Test fun `short or lettered numbers are refused`() {
        assertNull(PhoneNumbers.clean("12345"))
        assertNull(PhoneNumbers.clean("call me"))
        assertNull(PhoneNumbers.clean(""))
    }
}

class IntentsTest {
    @Test fun `whatsapp opens the chat with an unsent draft`() = assertEquals(
        IntentSpec("android.intent.action.VIEW", "https://wa.me/919876543210?text=Sample%20order%20ready", "com.whatsapp"),
        Intents.whatsapp("919876543210", "Sample order ready"),
    )

    @Test fun `whatsapp without text opens the chat only`() =
        assertEquals("https://wa.me/919876543210", Intents.whatsapp("919876543210", null).data)

    @Test fun `dialer only fills the number`() =
        assertEquals(IntentSpec("android.intent.action.DIAL", "tel:+919876543210"), Intents.dialer("919876543210"))

    @Test fun `only http and https links open`() {
        assertFailsWith<PhoneError> { Intents.web("javascript:alert(1)") }
        assertFailsWith<PhoneError> { Intents.web("file:///sdcard/x") }
        assertFailsWith<PhoneError> { Intents.web("intent://x#Intent;end") }
        assertEquals("https://example.com/a?b=1", Intents.web("https://example.com/a?b=1").data)
    }

    @Test fun `map searches the query`() = assertEquals("geo:0,0?q=Ring%20Road%20Surat", Intents.map("Ring Road Surat").data)

    @Test fun `system names open system screens`() {
        assertEquals("android.intent.category.APP_GALLERY", Intents.system("photos")?.category)
        assertEquals("android.intent.category.APP_GALLERY", Intents.system("Gallery")?.category)
        assertEquals("android.media.action.STILL_IMAGE_CAMERA", Intents.system("camera")?.action)
        assertNull(Intents.system("whatsapp"))
    }
}

class AppMatchTest {
    private val apps = listOf(
        AppEntry("WhatsApp", "com.whatsapp"),
        AppEntry("WhatsApp Business", "com.whatsapp.w4b"),
        AppEntry("Google Maps", "com.google.android.apps.maps"),
    )

    @Test fun `app names match loosely`() {
        assertEquals("com.whatsapp", AppMatch.best("whatsapp", apps)?.pkg)
        assertEquals("com.whatsapp.w4b", AppMatch.best("whatsapp business", apps)?.pkg)
        assertEquals("com.google.android.apps.maps", AppMatch.best("maps", apps)?.pkg)
        assertNull(AppMatch.best("tally", apps))
    }

    @Test fun `search lists matches best first and everything for a blank query`() {
        assertEquals(listOf("WhatsApp", "WhatsApp Business"), AppMatch.search("whats", apps).map { it.name })
        assertEquals(3, AppMatch.search("", apps).size)
    }
}

class ContactMatchTest {
    private val book = listOf(
        Contact("Ramesh Patel", "+91 98765 43210"),
        Contact("Ramesh Patel", "098765 43210"),  // the same number saved twice
        Contact("ramesh patel", "+91 91234 56789"),
        Contact("Suresh Kumar", "9123456780"),
        Contact("Balance check", "*121#"),
    )

    @Test fun `a name finds its contact with clean numbers`() = assertEquals(
        listOf(ContactHit("Ramesh Patel", listOf("919876543210", "919123456789"))),
        ContactMatch.search("ramesh", book),
    )

    @Test fun `bhai, ji and sir after a name are ignored`() {
        assertEquals("Ramesh Patel", ContactMatch.search("Ramesh bhai", book).single().name)
        assertEquals("Ramesh Patel", ContactMatch.search("patel ji", book).single().name)
        assertEquals("Suresh Kumar", ContactMatch.search("Suresh sir", book).single().name)
    }

    @Test fun `never the whole book, at most five, and no unusable numbers`() {
        assertEquals(emptyList(), ContactMatch.search("  ", book))
        assertEquals(emptyList(), ContactMatch.search("balance", book))
        val many = (1..8).map { Contact("Amit $it", "98765 4321$it") }
        assertEquals(5, ContactMatch.search("amit", many).size)
    }
}

class PlanTest {
    private val apps = listOf(AppEntry("WhatsApp", "com.whatsapp"), AppEntry("Google Maps", "com.google.android.apps.maps"))

    @Test fun `plan explains a missing app with the apps it has`() {
        val e = assertFailsWith<PhoneError> { PhoneTools.plan("open_app", obj("name" to "tally")) { apps } }
        assertTrue("WhatsApp" in e.message!!, e.message)
    }

    @Test fun `unknown tools are refused`() {
        assertFailsWith<PhoneError> { PhoneTools.plan("wipe_phone", obj()) { apps } }
    }

    @Test fun `open app finds the app or the system screen`() {
        assertEquals(AppEntry("WhatsApp", "com.whatsapp"), assertIs<Step.Launch>(PhoneTools.plan("open_app", obj("name" to "WhatsApp")) { apps }).app)
        assertIs<Step.Open>(PhoneTools.plan("open_app", obj("name" to "camera")) { apps })
    }

    @Test fun `whatsapp and dialer clean the number and refuse a bad one`() {
        val chat = assertIs<Step.Open>(PhoneTools.plan("open_whatsapp", obj("number" to "98765 43210", "text" to "Hi")) { apps })
        assertEquals("https://wa.me/919876543210?text=Hi", chat.spec.data)
        assertEquals("com.whatsapp.w4b", chat.fallbackPkg)
        assertFailsWith<PhoneError> { PhoneTools.plan("open_dialer", obj("number" to "abc")) { apps } }
    }

    @Test fun `find contact needs a name`() {
        assertEquals("Ramesh", assertIs<Step.FindContact>(PhoneTools.plan("find_contact", obj("query" to " Ramesh ")) { apps }).query)
        assertFailsWith<PhoneError> { PhoneTools.plan("find_contact", obj()) { apps } }
    }

    @Test fun `whatsapp without a number opens its send-to list with the text`() {
        val share = assertIs<Step.Open>(PhoneTools.plan("open_whatsapp", obj("text" to "hi")) { apps })
        assertEquals(IntentSpec("android.intent.action.SEND", pkg = "com.whatsapp", type = "text/plain", text = "hi"), share.spec)
        assertEquals("com.whatsapp.w4b", share.fallbackPkg)
        val e = assertFailsWith<PhoneError> { PhoneTools.plan("open_whatsapp", obj()) { apps } }
        assertTrue("find_contact" in e.message!!, e.message)
    }

    @Test fun `contact results say when to ask the person`() {
        val none = PhoneTools.contactsResult("Tally", emptyList())
        assertEquals(0, none["count"]!!.jsonPrimitive.content.toInt())
        assertTrue("Ask the person" in none["note"]!!.jsonPrimitive.content)
        val two = PhoneTools.contactsResult("Ramesh", listOf(ContactHit("Ramesh Patel", listOf("919876543210")),
            ContactHit("Ramesh Shah", listOf("919123456789"))))
        assertEquals("919876543210", two["contacts"]!!.jsonArray[0].jsonObject["numbers"]!!.jsonArray[0].jsonPrimitive.content)
        assertTrue("which" in two["note"]!!.jsonPrimitive.content)
        assertNull(PhoneTools.contactsResult("Ramesh", listOf(ContactHit("Ramesh Patel", listOf("919876543210"))))["note"])
    }

    @Test fun `list apps answers with names and packages`() {
        val step = assertIs<Step.Apps>(PhoneTools.plan("list_apps", obj("query" to "maps")) { apps })
        val out = PhoneTools.appsResult(step.list)
        assertEquals("com.google.android.apps.maps", out["apps"]!!.jsonArray[0].jsonObject["package"]!!.jsonPrimitive.content)
    }

    @Test fun `an outcome says when the person must tap`() {
        assertEquals("opened", PhoneTools.outcome("WhatsApp", shown = true)["status"]?.jsonPrimitive?.content)
        val tap = PhoneTools.outcome("WhatsApp", shown = false)
        assertEquals("tap_needed", tap["status"]?.jsonPrimitive?.content)
        assertTrue("tap" in tap["note"]!!.jsonPrimitive.content)
    }
}

class ProtocolTest {
    @Test fun `a call parses and a result answers it`() {
        val call = assertIs<Protocol.Incoming.Call>(Protocol.parse("""{"type":"call","id":"a1","tool":"open_app","args":{"name":"x"}}"""))
        assertEquals("a1", call.id)
        assertEquals("open_app", call.tool)
        assertEquals("x", call.args["name"]!!.jsonPrimitive.content)
        val result = kotlinx.serialization.json.Json.parseToJsonElement(Protocol.result("a1", obj("status" to "opened"))).jsonObject
        assertEquals("result", result["type"]!!.jsonPrimitive.content)
        assertEquals("a1", result["id"]!!.jsonPrimitive.content)
    }

    @Test fun `pongs and junk are told apart`() {
        assertIs<Protocol.Incoming.Pong>(Protocol.parse("""{"type":"pong"}"""))
        assertIs<Protocol.Incoming.Other>(Protocol.parse("not json"))
    }

    @Test fun `hello names the phone and its tools, with cards for maps and websites`() {
        val hello = kotlinx.serialization.json.Json.parseToJsonElement(Protocol.hello("Ramesh's phone", "0.1.0")).jsonObject
        assertEquals("hello", hello["type"]!!.jsonPrimitive.content)
        assertEquals("Ramesh's phone", hello["pc"]!!.jsonPrimitive.content)
        val tools = hello["tools"]!!.jsonArray.associate { it.jsonObject["name"]!!.jsonPrimitive.content to it.jsonObject["read_only"]!!.jsonPrimitive.content }
        assertEquals(mapOf("list_apps" to "true", "find_contact" to "true", "open_app" to "true", "open_whatsapp" to "true",
            "open_dialer" to "true", "open_map" to "false", "open_url" to "false"), tools)
    }
}
