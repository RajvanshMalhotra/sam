package ai.sam.app.safety

/**
 * Matches a caller's number against saved contacts however either was written:
 * "+91 98450-12345", "098450 12345" and "9845012345" are the same phone.
 */
object PhoneNumbers {
    /**
     * Digits only; for numbers of 10+ digits just the last 10, which drops India's +91 / 0091 and the
     * trunk 0 (mobiles and STD landlines are 10 digits). Short codes (112, 1800…) compare whole.
     * Two foreign numbers sharing their last 10 digits would match; on Indian phones that is acceptable.
     */
    fun key(raw: String?): String {
        val digits = raw.orEmpty().filter { it in '0'..'9' }
        return if (digits.length >= 10) digits.takeLast(10) else digits
    }

    fun same(a: String?, b: String?): Boolean {
        val k = key(a)
        return k.isNotEmpty() && k == key(b)
    }
}
