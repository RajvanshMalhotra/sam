package ai.sam.app

import ai.sam.app.safety.EmergencyContact
import ai.sam.app.safety.EmergencyContacts
import ai.sam.app.safety.PhoneNumbers
import org.junit.Assert.*
import org.junit.Test

class PhoneNumbersTest {
    @Test fun oneMobileWrittenEveryWayMatches() {
        val ways = listOf("+91 98450 12345", "+91-98450-12345", "098450 12345", "9845012345", "0091 9845012345", "(98450) 12345")
        for (a in ways) for (b in ways) assertTrue("$a vs $b", PhoneNumbers.same(a, b))
    }

    @Test fun stdLandlineMatchesWithOrWithoutCountryCode() {
        assertTrue(PhoneNumbers.same("080 2345 6789", "+91 80 2345 6789"))
    }

    @Test fun differentNumbersAndShortCodesDoNotCollide() {
        assertFalse(PhoneNumbers.same("9845012345", "9845012346"))
        assertFalse(PhoneNumbers.same("112", "+91 112"))   // "91112" is not "112"
        assertTrue(PhoneNumbers.same("112", "112"))
    }

    @Test fun unknownOrHiddenCallerNeverMatches() {
        assertFalse(PhoneNumbers.same("", ""))
        assertFalse(PhoneNumbers.same(null, null))
        assertFalse(PhoneNumbers.same("9845012345", null))
    }

    @Test fun savedContactsSkipDuplicatesAndEmptyNumbers() {
        val maa = EmergencyContact("Maa", "+91 98450 12345")
        val list = EmergencyContacts.withAdded(emptyList(), maa)
        assertEquals(listOf(maa), list)
        assertEquals(list, EmergencyContacts.withAdded(list, EmergencyContact("Mummy", "09845012345")))
        assertEquals(list, EmergencyContacts.withAdded(list, EmergencyContact("x", " - ")))
        assertEquals("98450 11111", EmergencyContacts.withAdded(list, EmergencyContact(" ", " 98450 11111 ")).last().name)
    }

    @Test fun contactsSurviveARoundTripAndDamagedDataReadsAsNone() {
        val list = listOf(EmergencyContact("Maa", "9845012345"), EmergencyContact("पापा", "9845099999"))
        assertEquals(list, EmergencyContacts.decode(EmergencyContacts.encode(list)))
        assertEquals(emptyList<EmergencyContact>(), EmergencyContacts.decode("{not json"))
        assertEquals(emptyList<EmergencyContact>(), EmergencyContacts.decode(null))
    }
}
