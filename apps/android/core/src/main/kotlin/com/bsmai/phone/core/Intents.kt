package com.bsmai.phone.core

import java.net.URI
import java.net.URLEncoder

/**
 * An Android intent as plain data. `category` set = a main-selector intent for that category (gallery, files);
 * `type` and `text` = a share (ACTION_SEND) of that text.
 */
data class IntentSpec(
    val action: String,
    val data: String? = null,
    val pkg: String? = null,
    val category: String? = null,
    val type: String? = null,
    val text: String? = null,
)

object Intents {
    const val VIEW = "android.intent.action.VIEW"
    const val DIAL = "android.intent.action.DIAL"
    const val MAIN = "android.intent.action.MAIN"
    const val SEND = "android.intent.action.SEND"
    const val WHATSAPP = "com.whatsapp"
    const val WHATSAPP_BUSINESS = "com.whatsapp.w4b"

    private fun encode(text: String) = URLEncoder.encode(text, Charsets.UTF_8).replace("+", "%20")

    /** The chat with `number` (digits with country code); `text` waits in the box until the person presses Send. */
    fun whatsapp(number: String, text: String?, pkg: String = WHATSAPP): IntentSpec {
        val draft = text?.trim()?.takeIf { it.isNotEmpty() }?.let { "?text=" + encode(it.take(2000)) } ?: ""
        return IntentSpec(VIEW, "https://wa.me/$number$draft", pkg)
    }

    /** WhatsApp's own "Send to" list with `text` ready; the person picks the chat and presses Send. */
    fun whatsappShare(text: String, pkg: String = WHATSAPP): IntentSpec =
        IntentSpec(SEND, pkg = pkg, type = "text/plain", text = text.trim().take(2000))

    /** The call screen with the number filled in; the person presses Call. */
    fun dialer(number: String): IntentSpec =
        IntentSpec(DIAL, if (number.length >= 11 && !number.startsWith("0")) "tel:+$number" else "tel:$number")

    fun map(query: String): IntentSpec = IntentSpec(VIEW, "geo:0,0?q=" + encode(query.trim().take(300)))

    fun web(url: String): IntentSpec {
        val u = url.trim()
        val uri = runCatching { URI(u) }.getOrNull()
        if (u.length > 2000 || uri == null || uri.scheme?.lowercase() !in setOf("http", "https") || uri.host.isNullOrBlank()) {
            throw PhoneError("Only http and https links open on the phone.")
        }
        return IntentSpec(VIEW, u)
    }

    /** Screens every phone has, whatever app provides them. */
    fun system(name: String): IntentSpec? = when (name.trim().lowercase()) {
        "camera" -> IntentSpec("android.media.action.STILL_IMAGE_CAMERA")
        "gallery", "photos", "photo", "pictures" -> IntentSpec(MAIN, category = "android.intent.category.APP_GALLERY")
        "files", "file manager", "downloads" -> IntentSpec(MAIN, category = "android.intent.category.APP_FILES")
        "contacts" -> IntentSpec(MAIN, category = "android.intent.category.APP_CONTACTS")
        "settings" -> IntentSpec("android.settings.SETTINGS")
        else -> null
    }
}
