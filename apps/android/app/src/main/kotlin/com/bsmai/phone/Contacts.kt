package com.bsmai.phone

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.ContactsContract.CommonDataKinds.Phone
import com.bsmai.phone.core.Contact
import com.bsmai.phone.core.PhoneError

/** The phone's saved numbers, for find_contact. ContactMatch picks the few that match; only those leave the phone. */
object Contacts {
    fun allowed(context: Context): Boolean =
        context.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED

    /** Every saved number with its contact's name. Without permission: asks the person, and tells the AI to wait. */
    fun read(context: Context): List<Contact> {
        if (!allowed(context)) {
            val ask = Intent(context, SetupActivity::class.java).putExtra(SetupActivity.EXTRA_ASK_CONTACTS, true)
            val asked = Opener.present(context, ask, "Allow BSM AI to find contacts",
                "Tap so BSM AI can find a number when you ask it to message or call someone.")
            throw PhoneError(
                if (asked == null) {
                    "BSM AI may not read this phone's contacts. Ask the person to open BSM AI, tap 'Allow contacts' and ask again."
                } else {
                    "BSM AI may not read this phone's contacts yet. The phone now asks the person to allow it: tell them to " +
                        "allow it and then ask again."
                },
            )
        }
        val out = mutableListOf<Contact>()
        context.contentResolver.query(Phone.CONTENT_URI, arrayOf(Phone.DISPLAY_NAME, Phone.NUMBER), null, null, null)?.use { c ->
            val name = c.getColumnIndexOrThrow(Phone.DISPLAY_NAME)
            val number = c.getColumnIndexOrThrow(Phone.NUMBER)
            while (c.moveToNext()) {
                val n = c.getString(name) ?: continue
                val num = c.getString(number) ?: continue
                out += Contact(n, num)
            }
        }
        return out
    }
}
