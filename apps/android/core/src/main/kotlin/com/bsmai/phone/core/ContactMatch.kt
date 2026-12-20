package com.bsmai.phone.core

/** One phone number saved in the phone's contacts (a person with two numbers is two rows). */
data class Contact(val name: String, val number: String)

/** A contact found by name, with its usable numbers cleaned (digits with country code), each once. */
data class ContactHit(val name: String, val numbers: List<String>)

/** Finding a person in the phone's contacts by what they were called ("Ramesh bhai"). Never the whole book. */
object ContactMatch {
    const val LIMIT = 5

    /** Words people put after a name that are not part of it. */
    private val POLITE = setOf("bhai", "bhaiya", "ji", "sir", "madam", "mam", "sahab", "saheb", "seth", "didi", "ben")

    private fun words(s: String) = s.lowercase().split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }

    fun search(query: String, contacts: List<Contact>, limit: Int = LIMIT): List<ContactHit> {
        val all = words(query)
        val q = all.filterNot { it in POLITE }.ifEmpty { all }.joinToString(" ")
        if (q.isEmpty()) return emptyList()
        return contacts
            .groupBy { it.name.trim().lowercase() }
            .mapNotNull { (_, rows) ->
                val numbers = rows.mapNotNull { PhoneNumbers.clean(it.number) }.distinct()
                if (numbers.isEmpty()) null else ContactHit(rows.first().name.trim(), numbers)
            }
            .map { it to AppMatch.score(q, AppEntry(it.name, "")) }
            .filter { it.second > 0 }
            .sortedWith(compareByDescending<Pair<ContactHit, Int>> { it.second }.thenBy { it.first.name.length }.thenBy { it.first.name })
            .map { it.first }
            .take(limit)
    }
}
