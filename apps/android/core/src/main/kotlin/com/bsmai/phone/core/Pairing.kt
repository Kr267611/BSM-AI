package com.bsmai.phone.core

import java.net.URI
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/** PKCE (RFC 7636): only the app that made the verifier can trade the one-time code (same as apps/api/app/pc_link.py). */
object Pkce {
    private val b64 = Base64.getUrlEncoder().withoutPadding()

    fun verifier(): String = b64.encodeToString(ByteArray(32).also { SecureRandom().nextBytes(it) })

    fun challenge(verifier: String): String =
        b64.encodeToString(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII)))
}

/** The pairing page and the way back into the app (bsmai://linked?code=...). */
object LinkUrls {
    const val SCHEME = "bsmai"
    const val HOST = "linked"

    private fun encode(text: String) = URLEncoder.encode(text, Charsets.UTF_8).replace("+", "%20")

    fun start(web: String, challenge: String, phone: String): String =
        "${web.trimEnd('/')}/link?app=phone&challenge=$challenge&pc=${encode(phone.take(60))}"

    private fun query(uri: String): Map<String, String>? {
        val u = runCatching { URI(uri) }.getOrNull() ?: return null
        if (u.scheme != SCHEME || u.host != HOST) return null
        return (u.rawQuery ?: "").split("&").filter { "=" in it }.associate {
            val (k, v) = it.split("=", limit = 2)
            k to java.net.URLDecoder.decode(v, Charsets.UTF_8)
        }
    }

    /** The one-time code, or null when the link is not ours or the person cancelled. */
    fun code(uri: String): String? = query(uri)?.get("code")?.takeIf { it.isNotEmpty() }

    fun cancelled(uri: String): Boolean = query(uri)?.get("cancel") == "1"

    /** The website's login page takes the token in the #fragment, which never reaches a server log. */
    fun login(web: String, token: String, name: String, email: String): String =
        "${web.trimEnd('/')}/login#token=${encode(token)}&name=${encode(name)}&email=${encode(email)}&next=${encode("/")}"
}

/** Seconds to wait before reconnecting: 2, 4, 8, ... at most a minute. */
object Backoff {
    fun delaySeconds(attempt: Int): Int = if (attempt >= 6) 60 else minOf(60, 1 shl attempt.coerceAtLeast(1))
}
