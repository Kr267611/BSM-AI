package com.bsmai.phone.core

/** A rectangle on the screen in real pixels. */
data class Bounds(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val centerX get() = (left + right) / 2
    val centerY get() = (top + bottom) / 2
    val isEmpty get() = right <= left || bottom <= top
    fun contains(x: Int, y: Int) = x in left until right && y in top until bottom
}

/**
 * A plain copy of one Accessibility node, so the reading rules can be tested without a phone.
 * `key` is the app's index of the real node, to act on it later.
 */
data class ScreenNode(
    val key: Int = -1,
    val cls: String = "",
    val text: String = "",
    val desc: String = "",
    val hint: String = "",
    val viewId: String = "",
    val bounds: Bounds,
    val clickable: Boolean = false,
    val editable: Boolean = false,
    val scrollable: Boolean = false,
    val checkable: Boolean = false,
    val checked: Boolean = false,
    val enabled: Boolean = true,
    val password: Boolean = false,
    val focused: Boolean = false,
    val children: List<ScreenNode> = emptyList(),
)

/** One line of the list the AI reads: `e7 button "Send" [final]`. */
data class Element(val ref: String, val role: String, val name: String, val value: String?, val flags: List<String>, val node: ScreenNode) {
    fun line(): String = buildString {
        append(ref).append(' ').append(role)
        if (name.isNotEmpty()) append(" \"").append(name).append('"')
        if (value != null) append(" = \"").append(value).append('"')
        if (flags.isNotEmpty()) append(" [").append(flags.joinToString(", ")).append(']')
    }
}

/** The screen as the AI sees it: every element has a ref; `shown` are the ones in this answer. */
data class ScreenList(val app: String, val pkg: String, val elements: List<Element>, val shown: List<Element>, val truncated: Boolean) {
    fun text(): String = buildString {
        append(app).append(" (").append(pkg).append(')')
        shown.forEach { append('\n').append(it.line()) }
        if (truncated) append('\n').append(MORE)
    }

    fun find(ref: String): Element? = elements.firstOrNull { it.ref == ref }

    companion object {
        const val MORE = "(more on screen: scroll, or read with a query)"
    }
}

object ScreenReader {
    const val MAX_ELEMENTS = 150
    const val MAX_CHARS = 6000
    private const val MAX_NAME = 80

    private fun clip(s: String) = s.replace(Regex("\\s+"), " ").trim().let { if (it.length > MAX_NAME) it.take(MAX_NAME - 1) + "…" else it }

    private fun simple(cls: String) = cls.substringAfterLast('.')

    private fun idLabel(viewId: String) = viewId.substringAfter(":id/", "").replace('_', ' ')

    private fun role(n: ScreenNode): String {
        val c = simple(n.cls)
        return when {
            n.editable || "EditText" in c -> "textbox"
            "CheckBox" in c -> "checkbox"
            "Switch" in c || "ToggleButton" in c -> "switch"
            "RadioButton" in c -> "radio"
            n.scrollable && !n.clickable -> "list"
            n.clickable || n.checkable || "Button" in c -> "button"
            "ImageView" in c -> "image"
            else -> "text"
        }
    }

    private fun interactive(n: ScreenNode) = n.clickable || n.editable || n.scrollable || n.checkable

    private fun texts(n: ScreenNode): List<String> =
        listOfNotNull(n.text.ifBlank { n.desc }.takeIf { it.isNotBlank() }) + n.children.flatMap { texts(it) }

    /** Plain texts inside a button become its name and are not listed again; lists keep their rows. */
    private fun covers(n: ScreenNode) = (n.clickable || n.checkable) && !n.scrollable && !n.editable

    private fun collect(n: ScreenNode, covered: Boolean, out: MutableList<ScreenNode>) {
        val visible = !n.bounds.isEmpty
        if (visible && (interactive(n) || (!covered && (n.text.isNotBlank() || n.desc.isNotBlank())))) out += n
        n.children.forEach { collect(it, covered || (visible && covers(n)), out) }
    }

    private fun element(ref: String, n: ScreenNode): Element {
        val role = role(n)
        val secret = role == "textbox" && Safety.isSecret(n)
        val name = clip(
            when (role) {
                "textbox" -> n.hint.ifBlank { n.desc }.ifBlank { idLabel(n.viewId) }
                else -> n.text.ifBlank { n.desc }.ifBlank {
                    if (covers(n)) texts(n).joinToString(" · ") else ""
                }.ifBlank { if (role == "button") idLabel(n.viewId) else "" }
            },
        )
        val value = if (role == "textbox" && !secret && n.text.isNotBlank() && n.text != n.hint) clip(n.text) else null
        val flags = buildList {
            if (role == "button" && Safety.isFinalName(name, n.viewId)) add("final")
            if (secret) add("secret")
            if (!n.enabled) add("disabled")
            if (n.checkable) add(if (n.checked) "checked" else "unchecked")
            if (n.focused) add("focused")
        }
        return Element(ref, role, name, value, flags, n)
    }

    /** The screen as a short list; `query` keeps only elements whose name or value contains it. */
    fun build(app: String, pkg: String, root: ScreenNode, query: String = ""): ScreenList {
        val nodes = mutableListOf<ScreenNode>()
        collect(root, false, nodes)
        val ordered = nodes.withIndex().sortedWith(compareBy({ it.value.bounds.top }, { it.value.bounds.left }, { it.index }))
        val all = ordered.mapIndexed { i, it -> element("e${i + 1}", it.value) }
        val q = query.trim().lowercase()
        val matching = if (q.isEmpty()) all else all.filter { q in it.name.lowercase() || q in (it.value ?: "").lowercase() }
        val shown = mutableListOf<Element>()
        var chars = app.length + pkg.length + 3
        for (e in matching) {
            val size = e.line().length + 1
            if (shown.size >= MAX_ELEMENTS || chars + size > MAX_CHARS) break
            shown += e
            chars += size
        }
        return ScreenList(app, pkg, all, shown, shown.size < matching.size)
    }
}
