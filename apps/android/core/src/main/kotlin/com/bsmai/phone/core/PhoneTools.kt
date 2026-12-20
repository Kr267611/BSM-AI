package com.bsmai.phone.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.addJsonObject

/** What the phone should do for one tool call. */
sealed interface Step {
    /** Open an intent; `fallbackPkg` is tried when `spec.pkg` is not installed. */
    data class Open(val spec: IntentSpec, val what: String, val fallbackPkg: String? = null) : Step
    data class Launch(val app: AppEntry) : Step
    data class Apps(val list: List<AppEntry>) : Step
}

object PhoneTools {
    private fun text(args: JsonObject, key: String): String =
        (args[key] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull?.trim() ?: ""

    private fun required(args: JsonObject, key: String): String =
        text(args, key).ifEmpty { throw PhoneError("'$key' is missing.") }

    private fun number(args: JsonObject): String {
        val raw = required(args, "number")
        return PhoneNumbers.clean(raw) ?: throw PhoneError("'$raw' is not a phone number.")
    }

    /** Throws PhoneError with a message for the AI when the call cannot be done. */
    fun plan(tool: String, args: JsonObject, apps: () -> List<AppEntry>): Step = when (tool) {
        "list_apps" -> Step.Apps(AppMatch.search(text(args, "query"), apps()))
        "open_app" -> {
            val name = required(args, "name")
            Intents.system(name)?.let { Step.Open(it, name) }
                ?: apps().let { all -> AppMatch.best(name, all)?.let { Step.Launch(it) } ?: throw PhoneError(noApp(name, all)) }
        }
        "open_whatsapp" -> Step.Open(Intents.whatsapp(number(args), text(args, "text")), "WhatsApp", Intents.WHATSAPP_BUSINESS)
        "open_dialer" -> Step.Open(Intents.dialer(number(args)), "the call screen")
        "open_map" -> Step.Open(Intents.map(required(args, "query")), "Maps")
        "open_url" -> Step.Open(Intents.web(required(args, "url")), "the website")
        else -> throw PhoneError("'$tool' is not allowed on this phone.")
    }

    private fun noApp(name: String, apps: List<AppEntry>): String {
        val some = AppMatch.closest(name, apps).joinToString(", ") { it.name }
        return "No app named '$name' on this phone." + (if (some.isNotEmpty()) " Apps it has: $some. list_apps shows all." else "")
    }

    fun appsResult(list: List<AppEntry>): JsonObject = buildJsonObject {
        put("count", list.size)
        putJsonArray("apps") { list.forEach { addJsonObject { put("name", it.name); put("package", it.pkg) } } }
    }

    /** shown = the app opened on screen; otherwise the phone put up a notification the person must tap. */
    fun outcome(what: String, shown: Boolean): JsonObject = buildJsonObject {
        put("status", if (shown) "opened" else "tap_needed")
        put("opened", what)
        if (!shown) put("note", "The phone shows a notification; the person must tap it to open $what.")
    }
}
