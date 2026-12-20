package com.bsmai.phone.core

/**
 * What BSM AI must not do on the phone without the person: press a button that sends, pays or deletes (that takes
 * screen_final_tap and its card), type into a password/OTP/PIN field, or touch bank, UPI and wallet apps and Settings.
 */
object Safety {
    private val FINAL_WORDS = setOf(
        "send", "submit", "pay", "delete", "remove", "post", "publish", "order", "buy", "purchase", "confirm", "save",
        "apply", "approve", "transfer", "share", "call", "dial", "reply", "checkout", "sign", "bhejo", "bhejein",
        "bhejiye", "jama",
    )
    private val FINAL_HINDI = listOf("भेजें", "भेजो", "भेजिए", "भुगतान", "पुष्टि", "हटाएं", "हटाओ", "खरीदें", "ऑर्डर", "कॉल")
    private const val BUTTON_WORDS = 5  // longer text is a message or a row, not a button's label
    private val SECRET_WORDS = setOf("password", "passwd", "pwd", "passcode", "otp", "pin", "mpin", "tpin", "upi", "cvv", "cvc")
    private val SEARCH_WORDS = setOf("search", "khojo", "query")
    private val MONEY_WORDS = setOf("bank", "banking", "upi", "wallet", "pay")

    /** Settings and installers (they could switch BSM AI's own permissions), payment apps that need no "pay" word. */
    private val BLOCKED = setOf(
        "com.android.settings", "com.android.packageinstaller", "com.google.android.packageinstaller",
        "com.android.permissioncontroller", "com.google.android.permissioncontroller", "com.miui.securitycenter",
        "com.coloros.safecenter", "com.oplus.safecenter", "com.google.android.apps.nbu.paisa.user", "com.phonepe.app",
        "net.one97.paytm", "in.org.npci.upiapp", "com.dreamplug.androidapp", "com.mobikwik_new", "com.freecharge.android",
    )

    /** Words of `text`: camelCase and `_` split, lower case; Hindi letters with their vowel signs stay whole. */
    fun tokens(text: String): List<String> =
        text.replace(Regex("([a-z])([A-Z])"), "$1 $2").lowercase()
            .split(Regex("[^\\p{L}\\p{N}\\p{M}]+")).filter { it.isNotEmpty() }

    private fun idPart(viewId: String) = viewId.substringAfter(":id/", "")

    /** A button label (at most 5 words) or a view id that says the tap sends, pays, deletes ... */
    fun isFinalName(name: String, viewId: String = ""): Boolean {
        val words = tokens(name)
        val label = words.size in 1..BUTTON_WORDS &&
            (words.any { it in FINAL_WORDS } || FINAL_HINDI.any { it in name })
        return label || tokens(idPart(viewId)).any { it in FINAL_WORDS }
    }

    fun isFinal(node: ScreenNode): Boolean = isFinalName(node.text, node.viewId) || isFinalName(node.desc)

    /** A field BSM AI never types into and never reads out. */
    fun isSecret(node: ScreenNode): Boolean =
        node.password || tokens("${node.hint} ${idPart(node.viewId)} ${node.desc}").any { it in SECRET_WORDS }

    /** Enter is allowed only here (elsewhere it may send a message). */
    fun isSearchField(node: ScreenNode): Boolean =
        tokens("${node.hint} ${idPart(node.viewId)} ${node.desc}").any { it in SEARCH_WORDS } || "खोजें" in node.hint

    /** Apps BSM AI never reads or uses: its own, Settings, installers, banks, UPI apps and wallets. */
    fun isBlocked(pkg: String, appName: String, ownPkg: String): Boolean {
        if (pkg == ownPkg || pkg in BLOCKED) return true
        val words = pkg.lowercase().split('.', '_') + tokens(appName)
        return words.any { it in MONEY_WORDS || it.startsWith("bank") || it.startsWith("upi") }
    }
}
