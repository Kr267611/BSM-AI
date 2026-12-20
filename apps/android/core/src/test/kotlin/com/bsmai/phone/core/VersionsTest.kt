package com.bsmai.phone.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class VersionsTest {
    @Test fun `newer compares numbers not text`() {
        assertTrue(Versions.newer("0.1.9", "0.1.10"))
        assertFalse(Versions.newer("0.2.0", "0.1.10"))
        assertFalse(Versions.newer("0.1.0", "0.1.0"))
        assertFalse(Versions.newer("0.1.0", "latest"))
        assertFalse(Versions.newer("0.1.0", "1.0"))
    }

    @Test fun `sha256 file gives the hash`() {
        assertEquals("a".repeat(64), Versions.parseSha256("${"A".repeat(64)}  BSM-AI.apk\n"))
        assertNull(Versions.parseSha256("not a hash"))
    }

    @Test fun `sha256 of bytes`() =
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", Versions.sha256Hex("abc".toByteArray()))

    @Test fun `sha256 of a stream matches bytes`() =
        assertEquals(Versions.sha256Hex(ByteArray(200_000) { it.toByte() }),
            Versions.sha256Hex(ByteArray(200_000) { it.toByte() }.inputStream()))

    @Test fun `offer only a newer version with https downloads`() {
        val url = "https://github.com/x/y/releases/download/android-v0.1.1/BSM-AI.apk"
        val sha = "$url.sha256"
        assertEquals(Versions.Offer("0.1.1", url, sha), Versions.offer("0.1.0", "0.1.1", url, sha))
        assertNull(Versions.offer("0.1.1", "0.1.1", url, sha))
        assertNull(Versions.offer("0.1.0", "0.1.1", url.replace("https", "http"), sha))
        assertNull(Versions.offer("0.1.0", "0.1.1", url, "file:///sdcard/x.sha256"))
        assertNull(Versions.offer("0.1.0", "0.1.1", null, sha))
        assertNull(Versions.offer("0.1.0", null, url, sha))
    }
}
