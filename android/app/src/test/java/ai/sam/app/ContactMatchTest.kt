package ai.sam.app

import ai.sam.app.phone.Contact
import ai.sam.app.phone.ContactMatch
import ai.sam.app.phone.Pick
import org.junit.Assert.assertEquals
import org.junit.Test

class ContactMatchTest {
    private val book = listOf(
        Contact("Mom", "+91 98100 00001"), Contact("Papa Ji", "98100 00002"),
        Contact("Rahul Sharma", "98100 00003"), Contact("Rahul Gupta", "98100 00004"),
        Contact("Rahul Sharma", "011 2345 6789"), Contact("Priya", "98100 00005"),
    )

    @Test fun aFamilyWordFindsHowItIsSaved() =
        assertEquals(Pick.One(book[0]), ContactMatch.pick("Mummy", book))

    @Test fun aFullNameCallsThatPerson() =
        assertEquals(Pick.One(book[2]), ContactMatch.pick("Rahul Sharma", book))

    @Test fun twoPeopleWithThatNameAreAskedAbout() =
        assertEquals(Pick.Several(listOf("Rahul Gupta", "Rahul Sharma")), ContactMatch.pick("rahul", book))

    @Test fun aNumberSaidAloudIsDialledAsIs() =
        assertEquals(Pick.One(Contact("98100 12345", "9810012345")), ContactMatch.pick("98100 12345", book))

    @Test fun someoneNotSavedIsNotGuessed() =
        assertEquals(Pick.None, ContactMatch.pick("Ankit", book))

    @Test fun papaAndPrefixesWork() {
        assertEquals(Pick.One(book[1]), ContactMatch.pick("papa ko", book))
        assertEquals(Pick.One(book[5]), ContactMatch.pick("Priya", book))
    }
}
