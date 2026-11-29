"""
Anonymiser: house numbers and dates without a year (December 2026,
testers' feedback of 26 Nov 2026).

- The house number goes with the street: "C/ Mayor, 5" -> only the
  address placeholder (floor and door, already handled, still go too).
- Day and month without a year ("12 de noviembre") are hidden as a date.
- Everything else stays as it was: numbers that are not house numbers,
  "duerme en la calle", full dates, and words like "may".
"""

import unittest

from services.anonymizer import anonymize


class HouseNumberTests(unittest.TestCase):
    def test_house_number_after_a_comma_goes_with_the_street(self):
        for text in ("Vive en C/ Mayor, 5. Sin cambios.",
                     "Vive en Calle Mayor, 5B.",
                     "Vive en Calle Mayor, 5-2B.",
                     "Vive en Calle Mayor, nº 5.",
                     "Vive en Calle Mayor, número 5, bajo.",
                     "La visita fue en Calle Mayor, 5."):
            out = anonymize(text)
            self.assertIn("[DIRECCIÓN]", out, text)
            self.assertNotIn("Mayor", out, text)
            self.assertNotRegex(out, r"\d", text)

    def test_house_number_floor_and_door_together(self):
        out = anonymize("Vive en C/ Mayor, 5, 2º izda con su madre.")
        self.assertEqual(out, "Vive en [DIRECCIÓN] con su madre.")

    def test_after_lives_in_the_number_is_no_longer_left_behind(self):
        # Before: "vive en [LUGAR] 5." -- the street was taken as a place.
        self.assertEqual(anonymize("Vive en Calle Mayor 5."), "Vive en [DIRECCIÓN].")

    def test_a_number_that_is_not_a_house_number_stays(self):
        for text, kept in (("Vive en Calle Mayor, 5 personas viven allí.", "5 personas"),
                           ("Vive en Calle Mayor, 5 y su madre también.", "5 y su madre")):
            out = anonymize(text)
            self.assertIn("[DIRECCIÓN]", out)
            self.assertIn(kept, out)

    def test_street_named_after_a_date_is_an_address(self):
        self.assertEqual(anonymize("Vive en Plaza 2 de Mayo, 3."), "Vive en [DIRECCIÓN].")

    def test_homelessness_phrase_still_untouched(self):
        text = "duerme en la calle desde hace 12 días."
        self.assertEqual(anonymize(text), text)

    def test_placeholder_in_each_language(self):
        self.assertEqual(anonymize("Bizi da Kale Nagusia, 5.", "Euskera"), "Bizi da [HELBIDEA].")
        self.assertIn("[ADDRESS]", anonymize("Vive en C/ Mayor, 5.", "English"))


class DayMonthDateTests(unittest.TestCase):
    def test_spanish(self):
        self.assertEqual(anonymize("La cita fue el 12 de noviembre."), "La cita fue el [FECHA].")
        self.assertEqual(anonymize("Desde el 3 de Marzo no viene."), "Desde el [FECHA] no viene.")

    def test_basque(self):
        self.assertEqual(anonymize("Azaroaren 12an etorri zen.", "Euskera"), "[DATA] etorri zen.")
        self.assertEqual(anonymize("urriaren 3a", "Euskera"), "[DATA]")

    def test_english(self):
        out = anonymize("She came on 12 November and on November 12th.", "English")
        self.assertEqual(out, "She came on [DATE] and on [DATE].")
        self.assertEqual(anonymize("Seen on November 12, 2025.", "English"), "Seen on [DATE].")

    def test_full_dates_unchanged(self):
        self.assertEqual(anonymize("el 3 de marzo de 2025"), "el [FECHA]")
        self.assertEqual(anonymize("2025eko martxoaren 21ean", "Euskera"), "[DATA]")
        self.assertEqual(anonymize("on 12/11/2025", "English"), "on [DATE]")

    def test_lookalikes_stay(self):
        for text in ("3 de cada 5 veces.", "Students may attend 5 may sessions.",
                     "Tiene 2 hijos de 5 y 7 años."):
            self.assertEqual(anonymize(text), text)


if __name__ == "__main__":
    unittest.main()
