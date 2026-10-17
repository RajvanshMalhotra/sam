package ai.sam.app.phone

data class Contact(val name: String, val number: String)

sealed interface Pick {
    data class One(val contact: Contact) : Pick
    data class Several(val names: List<String>) : Pick
    data object None : Pick
}

/**
 * Who "Mummy ko call karo" means, from the phone's own contacts (they never leave the phone). A name said in full
 * wins; else every contact whose name has all the words said ("Rahul" → Rahul Sharma, Rahul Gupta: Sam asks which);
 * else family words match each other ("Mummy" is saved as "Mom" or "Maa"). A number said aloud is dialled as is.
 */
object ContactMatch {
    private val FAMILY = listOf(
        setOf("mummy", "mumma", "mom", "mommy", "maa", "ma", "mother", "mammi", "mamma", "amma"),
        setOf("papa", "pappa", "dad", "daddy", "father", "pitaji", "papaji", "abba"),
        setOf("bhai", "bhaiya", "bro", "brother"),
        setOf("didi", "sis", "sister", "behen"),
        setOf("wife", "biwi", "patni"),
        setOf("husband", "pati"),
        setOf("dadi", "daadi", "grandma"),
        setOf("dada", "dadaji", "grandpa"),
        setOf("nani", "naniji"),
        setOf("nana", "nanaji"),
    )

    fun words(s: String): List<String> = s.lowercase().split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotBlank() }

    fun pick(who: String, contacts: List<Contact>): Pick {
        val digits = who.filter { it.isDigit() }
        if (digits.length >= 3 && who.none { it.isLetter() }) return Pick.One(Contact(who.trim(), digits))
        val want = words(who).filterNot { it == "ko" }
        if (want.isEmpty()) return Pick.None
        val byName = contacts.filter { it.name.isNotBlank() }.groupBy { it.name.trim() }.mapValues { it.value.first() }
        byName.filterKeys { words(it) == want }.values.singleOrNull()?.let { return Pick.One(it) }
        var found = byName.filterKeys { name ->
            val have = words(name)
            want.all { w -> have.any { it == w || (w.length >= 3 && it.startsWith(w)) } }
        }
        if (found.isEmpty()) {
            val family = FAMILY.firstOrNull { set -> want.any { it in set } }
            if (family != null) found = byName.filterKeys { name -> words(name).any { it in family } }
        }
        return when (found.size) {
            0 -> Pick.None
            1 -> Pick.One(found.values.first())
            else -> Pick.Several(found.keys.sorted().take(5))
        }
    }
}
