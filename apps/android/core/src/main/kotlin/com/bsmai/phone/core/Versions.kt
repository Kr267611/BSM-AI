package com.bsmai.phone.core

import java.io.InputStream
import java.security.MessageDigest

/** App updates: is the server's version newer, and is the downloaded APK the one the release names. */
object Versions {
    private val VERSION = Regex("\\d+\\.\\d+\\.\\d+")
    private val HASH = Regex("\\b[0-9a-fA-F]{64}\\b")

    private fun parts(v: String) = v.split(".").map { it.toInt() }

    /** Only plain three-number versions count; anything else is never newer. */
    fun newer(current: String, latest: String): Boolean {
        if (!VERSION.matches(current) || !VERSION.matches(latest)) return false
        val (a, b) = parts(current) to parts(latest)
        for (i in 0..2) if (a[i] != b[i]) return b[i] > a[i]
        return false
    }

    /** A version the server offers, with where to download it and its hash file. */
    data class Offer(val version: String, val url: String, val sha256Url: String)

    /** What /api/phone/version offers, if it is newer than this app and both downloads are https. */
    fun offer(current: String, version: String?, url: String?, sha256Url: String?): Offer? {
        if (version == null || url == null || sha256Url == null) return null
        if (!url.startsWith("https://") || !sha256Url.startsWith("https://")) return null
        return if (newer(current, version)) Offer(version, url, sha256Url) else null
    }

    fun sha256Hex(bytes: ByteArray): String = hex(MessageDigest.getInstance("SHA-256").digest(bytes))

    /** The same for a file, read in pieces so a large APK is never held in memory. */
    fun sha256Hex(input: InputStream): String {
        val digest = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(64 * 1024)
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            digest.update(buffer, 0, n)
        }
        return hex(digest.digest())
    }

    private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it) }

    /** The hash in a release's .sha256 file ("<hash>  BSM-AI.apk"), lowercase. */
    fun parseSha256(text: String): String? = HASH.find(text)?.value?.lowercase()
}
