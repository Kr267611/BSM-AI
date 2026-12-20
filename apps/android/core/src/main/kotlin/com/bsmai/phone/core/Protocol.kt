package com.bsmai.phone.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/** A message for the AI: the phone could not do what it was asked, and why. */
class PhoneError(message: String) : Exception(message)

/** The messages on the WebSocket to the server's /api/pc/connect, the same ones the PC connector uses. */
object Protocol {
    /** Close codes from the server. */
    const val REVOKED = 4401
    const val REPLACED = 4000

    /** The phone's tools and whether each may run without a card (the server keeps its own table and wins). */
    val TOOLS = linkedMapOf(
        "list_apps" to true, "find_contact" to true, "open_app" to true, "open_whatsapp" to true, "open_dialer" to true,
        "open_map" to false, "open_url" to false,
    )

    /** Listed only while the phone's Accessibility service is on (Stage 2: screen control and the WhatsApp send). */
    val SCREEN_TOOLS = linkedMapOf(
        "send_whatsapp" to false, "screen_start" to false, "screen_read" to true, "screen_tap" to true,
        "screen_type" to true, "screen_swipe" to true, "screen_key" to true, "screen_shot" to true,
        "screen_final_tap" to false,
    )

    sealed interface Incoming {
        data class Call(val id: String, val tool: String, val args: JsonObject) : Incoming
        data object Pong : Incoming
        data object Other : Incoming
    }

    /** `screen`: the screenshot size (width to height) while Accessibility is on; null = off. */
    fun hello(phone: String, version: String, screen: Pair<Int, Int>? = null): String = buildJsonObject {
        put("type", "hello")
        put("version", version)
        put("pc", phone)
        if (screen != null) {
            putJsonObject("screen") {
                put("width", screen.first)
                put("height", screen.second)
                putJsonArray("off") {}
            }
        }
        putJsonArray("tools") {
            (if (screen != null) TOOLS + SCREEN_TOOLS else TOOLS).forEach { (name, readOnly) ->
                addJsonObject {
                    put("name", name)
                    put("description", "")
                    put("read_only", readOnly)
                    putJsonObject("input_schema") {
                        put("type", "object")
                        putJsonObject("properties") {}
                    }
                }
            }
        }
    }.toString()

    fun parse(text: String): Incoming {
        val o = runCatching { Json.parseToJsonElement(text).jsonObject }.getOrNull() ?: return Incoming.Other
        return when (o["type"]?.jsonPrimitive?.contentOrNull) {
            "call" -> Incoming.Call(
                o["id"]?.jsonPrimitive?.contentOrNull ?: return Incoming.Other,
                o["tool"]?.jsonPrimitive?.contentOrNull ?: "",
                o["args"] as? JsonObject ?: JsonObject(emptyMap()),
            )
            "pong" -> Incoming.Pong
            else -> Incoming.Other
        }
    }

    fun result(id: String, result: JsonElement): String = buildJsonObject {
        put("type", "result")
        put("id", id)
        put("result", result)
    }.toString()

    fun error(id: String, message: String): String = buildJsonObject {
        put("type", "error")
        put("id", id)
        put("error", message.take(500))
    }.toString()

    fun ping(): String = """{"type":"ping"}"""
}
