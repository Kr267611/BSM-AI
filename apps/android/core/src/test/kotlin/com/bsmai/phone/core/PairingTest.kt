package com.bsmai.phone.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class PairingTest {
    @Test fun `challenge matches RFC 7636`() =
        assertEquals("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", Pkce.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"))

    @Test fun `verifiers are 43 url-safe characters and differ`() {
        val a = Pkce.verifier()
        assertTrue(Regex("[A-Za-z0-9_-]{43}").matches(a), a)
        assertNotEquals(a, Pkce.verifier())
    }

    @Test fun `the code comes back only from bsmai linked`() {
        assertEquals("abc", LinkUrls.code("bsmai://linked?code=abc"))
        assertNull(LinkUrls.code("bsmai://linked?cancel=1"))
        assertNull(LinkUrls.code("https://evil.example/linked?code=abc"))
        assertNull(LinkUrls.code("bsmai://other?code=abc"))
        assertTrue(LinkUrls.cancelled("bsmai://linked?cancel=1"))
    }

    @Test fun `start link names the phone`() = assertEquals(
        "https://web.example/link?app=phone&challenge=${"c".repeat(43)}&pc=Pixel%208",
        LinkUrls.start("https://web.example", "c".repeat(43), "Pixel 8"),
    )

    @Test fun `the login page takes the token in the fragment`() = assertEquals(
        "https://web.example/login#token=t.1&name=Ramesh%20K&email=r%40example.com&next=%2F",
        LinkUrls.login("https://web.example", "t.1", "Ramesh K", "r@example.com"),
    )

    @Test fun `reconnects back off to a minute`() =
        assertEquals(listOf(2, 4, 8, 16, 32, 60, 60), (1..7).map(Backoff::delaySeconds))
}
