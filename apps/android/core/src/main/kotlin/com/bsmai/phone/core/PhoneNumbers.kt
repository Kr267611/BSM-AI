package com.bsmai.phone.core

/** Phone numbers as people write them, made into digits with the country code (India when none is given). */
object PhoneNumbers {
    fun clean(raw: String): String? {
        if (raw.any { it.isLetter() }) return null
        var digits = raw.filter { it in '0'..'9' }
        if (digits.startsWith("00")) digits = digits.drop(2)
        val mobile = { d: String -> d.length == 10 && d[0] in '6'..'9' }
        return when {
            mobile(digits) -> "91$digits"
            digits.length == 11 && digits[0] == '0' && mobile(digits.drop(1)) -> "91" + digits.drop(1)
            digits.length == 12 && digits.startsWith("91") && mobile(digits.drop(2)) -> digits
            digits.length in 8..15 -> digits
            else -> null
        }
    }
}
