package com.bsmai.phone.core

/** An installed app with a launcher icon. */
data class AppEntry(val name: String, val pkg: String)

/** Finding an app by what the person called it ("whatsapp", "maps"). */
object AppMatch {
    private fun norm(s: String) = s.lowercase().filter { it.isLetterOrDigit() }
    private fun words(s: String) = s.lowercase().split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }

    /** 0 = no match; higher is better. */
    fun score(query: String, app: AppEntry): Int {
        val q = norm(query)
        val name = norm(app.name)
        if (q.isEmpty()) return 0
        return when {
            q == name || q == norm(app.pkg) -> 4
            name.startsWith(q) -> 3
            q in name -> 2
            words(query).all { it in name } -> 1
            else -> 0
        }
    }

    fun search(query: String, apps: List<AppEntry>, limit: Int = 50): List<AppEntry> {
        if (norm(query).isEmpty()) return apps.sortedBy { it.name.lowercase() }.take(limit)
        return apps.map { it to score(query, it) }
            .filter { it.second > 0 }
            .sortedWith(compareByDescending<Pair<AppEntry, Int>> { it.second }.thenBy { it.first.name.length }.thenBy { it.first.name })
            .map { it.first }
            .take(limit)
    }

    fun best(query: String, apps: List<AppEntry>): AppEntry? = search(query, apps, 1).firstOrNull()

    /** Apps whose names look most like the query (shared letter pairs), for "did you mean". */
    fun closest(query: String, apps: List<AppEntry>, limit: Int = 5): List<AppEntry> {
        val pairs = { s: String -> norm(s).windowed(2).toSet() }
        val q = pairs(query)
        return apps.sortedWith(compareByDescending<AppEntry> { (pairs(it.name) intersect q).size }.thenBy { it.name.lowercase() })
            .take(limit)
    }
}
