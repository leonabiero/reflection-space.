"""
Names at the start of a sentence (December 2026).

A name that is not on the first-names list and is only written at the start
of a sentence or line used to reach the AI ("Yerai tiene problemas..."), as
did a name with an English possessive ("Mikel's mother called.") or a
Basque case ending ("Mikelek esan du"). Such a word is now hidden when a
clue follows it (a person verb, a family word, a possessive, or two names
joined by and / y / eta + a plural verb) and it is not an ordinary word.
The same person keeps one number in every form, and the ending stays after
the placeholder ("[PERTSONA 1]ek esan du").

All names and cases are invented.
"""

import unittest

from services.anonymizer import anonymize


def _en(text):
    return anonymize(text, "English")


def _eu(text):
    return anonymize(text, "Euskera")


class YassinExamplesTests(unittest.TestCase):
    """The examples from the product owner, with "Yassin" (on the list) and
    "Yerai" (not on the list)."""

    def test_english(self):
        self.assertEqual(_en("Yassin has behavioural problems."), "[PERSON 1] has behavioural problems.")
        self.assertEqual(_en("Yerai has behavioural problems."), "[PERSON 1] has behavioural problems.")

    def test_spanish(self):
        self.assertEqual(anonymize("Yassin tiene problemas en el colegio."),
                         "[PERSONA 1] tiene problemas en el colegio.")
        self.assertEqual(anonymize("Yerai tiene problemas en el colegio."),
                         "[PERSONA 1] tiene problemas en el colegio.")

    def test_basque(self):
        self.assertEqual(_eu("Yassinek arazoak ditu ikastolan."), "[PERTSONA 1]ek arazoak ditu ikastolan.")
        self.assertEqual(_eu("Kerman etorri da gaur."), "[PERTSONA 1] etorri da gaur.")
        # An unknown name written only once, with an ending: the whole word is
        # hidden (the ending is only split off when the name itself is known,
        # so that "Karen" is never read as "Kar" + "en").
        self.assertEqual(_eu("Yeraik dio ez zaiola gustatzen."), "[PERTSONA 1] dio ez zaiola gustatzen.")
        self.assertEqual(_eu("Yerai etorri da. Yeraik dio ez zaiola gustatzen."),
                         "[PERTSONA 1] etorri da. [PERTSONA 1]k dio ez zaiola gustatzen.")
        self.assertEqual(_en("Karen says she is tired."), "[PERSON 1] says she is tired.")


class PossessiveTests(unittest.TestCase):
    def test_listed_name_with_possessive_at_sentence_start(self):
        self.assertEqual(_en("Mikel's mother called."), "[PERSON 1]'s mother called.")

    def test_unknown_name_with_possessive_at_sentence_start(self):
        self.assertEqual(_en("Yerai's mother called."), "[PERSON 1]'s mother called.")

    def test_possessive_keeps_the_same_number_and_is_never_a_place(self):
        self.assertEqual(_en("We met Mikel. Then we spoke to Mikel's mother."),
                         "We met [PERSON 1]. Then we spoke to [PERSON 1]'s mother.")

    def test_opening_word_is_not_swallowed(self):
        self.assertEqual(_en("We met Yerai. Later Yerai's sister came."),
                         "We met [PERSON 1]. Later [PERSON 1]'s sister came.")


class OtherCluesTests(unittest.TestCase):
    def test_family_word_after_the_name(self):
        self.assertEqual(anonymize("Nayara y su madre acuden hoy."), "[PERSONA 1] y su madre acuden hoy.")
        self.assertEqual(_en("Dalia and her brother came."), "[PERSON 1] and her brother came.")
        self.assertEqual(_eu("Aiora eta bere ahizpa etorri dira."), "[PERTSONA 1] eta bere ahizpa etorri dira.")

    def test_weak_verb_with_a_person_sign(self):
        self.assertEqual(_en("Kerman is twelve."), "[PERSON 1] is twelve.")
        self.assertEqual(_en("Anouar is her older brother."), "[PERSON 1] is her older brother.")
        self.assertEqual(anonymize("Zaloa está en casa con el bebé."), "[PERSONA 1] está en casa con el bebé.")
        self.assertEqual(_eu("Oinatz hamabi urtekoa da."), "[PERTSONA 1] hamabi urtekoa da.")

    def test_real_names_with_abstract_endings(self):
        self.assertEqual(anonymize("Soledad tiene ochenta años. La soledad le pesa."),
                         "[PERSONA 1] tiene ochenta años. La soledad le pesa.")
        self.assertEqual(anonymize("Purificación dice que no puede subir escaleras."),
                         "[PERSONA 1] dice que no puede subir escaleras.")
        self.assertEqual(anonymize("Comunicación es fluida."), "Comunicación es fluida.")


class TwoPeopleJoinedTests(unittest.TestCase):
    def test_two_names_with_a_plural_verb(self):
        self.assertEqual(anonymize("Yerai y Zaloa tienen dos hijos."),
                         "[PERSONA 1] y [PERSONA 2] tienen dos hijos.")
        self.assertEqual(_eu("Kerman eta Ane etorri dira."), "[PERTSONA 1] eta [PERTSONA 2] etorri dira.")
        self.assertEqual(_en("Dalia and Yerai have two children."),
                         "[PERSON 1] and [PERSON 2] have two children.")

    def test_ordinary_words_joined_stay_visible(self):
        self.assertEqual(_en("Housing and Assessment are both pending."),
                         "Housing and Assessment are both pending.")
        self.assertEqual(anonymize("Vivienda y Empleo son las prioridades."),
                         "Vivienda y Empleo son las prioridades.")

    def test_plural_verb_alone_is_not_a_clue(self):
        self.assertEqual(_eu("Gurasoak etorri dira."), "Gurasoak etorri dira.")
        self.assertEqual(_en("Teachers say he sits alone."), "Teachers say he sits alone.")


class BasqueEndingsTests(unittest.TestCase):
    def test_consonant_endings_keep_one_number(self):
        safe = _eu("Mikelek esan du. Mikelen ama etorri da. Mikeli deitu diogu. "
                   "Mikelekin hitz egin dugu. Mikelentzat zaila da. Mikelengana joan gara.")
        self.assertEqual(safe, "[PERTSONA 1]ek esan du. [PERTSONA 1]en ama etorri da. [PERTSONA 1]i deitu diogu. "
                               "[PERTSONA 1]ekin hitz egin dugu. [PERTSONA 1]entzat zaila da. "
                               "[PERTSONA 1]engana joan gara.")

    def test_vowel_endings_keep_one_number(self):
        safe = _eu("Anek esan du. Aneren ama etorri da. Aneri deitu diogu. Anerekin hitz egin dugu.")
        self.assertEqual(safe, "[PERTSONA 1]k esan du. [PERTSONA 1]ren ama etorri da. [PERTSONA 1]ri deitu diogu. "
                               "[PERTSONA 1]rekin hitz egin dugu.")

    def test_doubled_r(self):
        self.assertEqual(_eu("Gaur Iker etorri da. Gero Ikerrekin hitz egin dugu."),
                         "Gaur [PERTSONA 1] etorri da. Gero [PERTSONA 1]rekin hitz egin dugu.")

    def test_unknown_name_with_endings(self):
        self.assertEqual(_eu("Zaloak esan du ez dagoela ondo. Zaloaren ama gaixo dago. Zaloarekin hitz egingo dugu."),
                         "[PERTSONA 1]k esan du ez dagoela ondo. [PERTSONA 1]ren ama gaixo dago. "
                         "[PERTSONA 1]rekin hitz egingo dugu.")

    def test_same_person_in_the_middle_of_a_sentence(self):
        self.assertEqual(_eu("Gaur Mikel etorri da. Gero Mikelekin hitz egin dugu eta Mikelen amak deitu du."),
                         "Gaur [PERTSONA 1] etorri da. Gero [PERTSONA 1]ekin hitz egin dugu eta "
                         "[PERTSONA 1]en amak deitu du.")

    def test_two_people_with_endings_get_two_numbers(self):
        self.assertEqual(_eu("Mikelek eta Anek esan dute. Anerekin hitz egin dugu."),
                         "[PERTSONA 1]ek eta [PERTSONA 2]k esan dute. [PERTSONA 2]rekin hitz egin dugu.")

    def test_spanish_surname_ending_in_ez_is_not_split(self):
        safe = anonymize("Habló con Martín. Después llamó la señora Martínez.")
        self.assertNotIn("Martín", safe)
        self.assertNotIn("Martínez", safe)
        self.assertNotIn("]ez", safe)

    def test_names_in_capitals_with_endings(self):
        self.assertEqual(_eu("MIKELEK ESAN DU EZ DUELA NAHI."), "[PERTSONA 1]EK ESAN DU EZ DUELA NAHI.")
        self.assertEqual(_eu("GAUR ANEREKIN HITZ EGIN DUGU. ANEK DIO ONDO DAGOELA."),
                         "GAUR [PERTSONA 1]REKIN HITZ EGIN DUGU. [PERTSONA 1]K DIO ONDO DAGOELA.")

    def test_place_words_with_endings_stay_visible(self):
        for text in ("Ikastolan arazoak ditu.", "Ospitalera joan zen.", "Etxean ondo dago.",
                     "Bizi da Kale Nagusian.", "Atea itxita zegoen.", "Duela 3 urte etorri zen."):
            safe = _eu(text)
            self.assertEqual(safe.split()[0], text.split()[0], safe)


class OrdinaryWordsStayVisibleTests(unittest.TestCase):
    def test_sentence_openers_and_common_nouns(self):
        for lang, text in (
                ("English", "Today the family arrived. Housing is a problem. Currently they share a flat."),
                ("English", "Attendance is poor. Communication was difficult. Mum says he sleeps late."),
                ("English", "Breakfast is often skipped. Homework is not done. Contact has been difficult."),
                ("Español", "Hoy acude la familia. Ayer llamó la tutora. Actualmente comparten piso."),
                ("Español", "Transporte es una dificultad. Guardería es cara. Mamá dice que duerme tarde."),
                ("Euskera", "Gaur familia etorri da. Atzo tutoreak deitu du. Gaur egun pisua partekatzen dute."),
                ("Euskera", "Garraioa zailtasuna da. Loa eskasa da. Etxea txikia da. Familiak esan du.")):
            self.assertEqual(anonymize(text, lang), text)

    def test_word_written_in_small_letters_elsewhere(self):
        text = "Comedor escolar concedido. El comedor abre a las doce. Comedor es gratuito."
        self.assertEqual(anonymize(text), text)

    def test_sentence_start_verbs_are_not_names(self):
        self.assertEqual(anonymize("Tiene problemas en casa. Refiere que duerme mal."),
                         "Tiene problemas en casa. Refiere que duerme mal.")
        self.assertEqual(_eu("Etorri da gaur. Esan du ez duela nahi."), "Etorri da gaur. Esan du ez duela nahi.")


class HeadingsAndPdfLinesTests(unittest.TestCase):
    def test_headings_stay_visible(self):
        for lang, text in (("Español", "Situación familiar\nVive con su madre.\nObjetivos:\nMejorar la asistencia."),
                           ("English", "Family situation\nLives with her mother.\nObjectives:\nImprove attendance."),
                           ("Euskera", "Egoera familiarra\nAmarekin bizi da.\nHelburuak:\nAsistentzia hobetu.")):
            self.assertEqual(anonymize(text, lang), text)

    def test_names_after_headings_are_hidden(self):
        self.assertEqual(anonymize("Situación familiar\nYerai vive con su madre.\nObjetivos:"),
                         "Situación familiar\n[PERSONA 1] vive con su madre.\nObjetivos:")
        self.assertEqual(_en("Family situation\nNayara lives with her grandmother and two\nyounger siblings."),
                         "Family situation\n[PERSON 1] lives with her grandmother and two\nyounger siblings.")

    def test_clue_beats_a_short_broken_line(self):
        self.assertEqual(anonymize("Yerai tiene problemas en\nel colegio y en casa."),
                         "[PERSONA 1] tiene problemas en\nel colegio y en casa.")

    def test_clue_beats_a_line_ending_with_a_colon(self):
        self.assertEqual(anonymize("Situación familiar\nYerai refiere:\nque no quiere volver."),
                         "Situación familiar\n[PERSONA 1] refiere:\nque no quiere volver.")
        self.assertEqual(_en("Kerman says:\nI am fine."), "[PERSON 1] says:\nI am fine.")
        self.assertNotIn("Zaloa", _eu("Egoera familiarra\nZaloak esan du:"))

    def test_line_break_before_a_new_capitalised_line_is_not_crossed(self):
        text = "Valoración\nTiene buena disposición."
        self.assertEqual(anonymize(text), text)


class ExistingBehaviourTests(unittest.TestCase):
    def test_numbering_unchanged(self):
        self.assertEqual(anonymize("Ane Etxeberria habló con Mikel. Después Ane llamó a su madre, Lucía. Mikel no vino."),
                         "[PERSONA 1] habló con [PERSONA 2]. Después [PERSONA 1] llamó a su madre, [PERSONA 3]. "
                         "[PERSONA 2] no vino.")

    def test_listed_names_at_sentence_start_still_hidden(self):
        self.assertEqual(anonymize("Mikel dice que no vendrá."), "[PERSONA 1] dice que no vendrá.")

    def test_name_seen_elsewhere_still_hidden_at_sentence_start(self):
        self.assertEqual(_en("Yerai has problems. Later we spoke with Yerai about it."),
                         "[PERSON 1] has problems. Later we spoke with [PERSON 1] about it.")

    def test_anonymising_twice_changes_nothing(self):
        for lang, text in (("Euskera", "Mikelek esan du. Aneren ama etorri da."),
                           ("English", "Mikel's mother called. Yerai's sister came."),
                           ("Español", "Yerai y Zaloa tienen dos hijos.")):
            once = anonymize(text, lang)
            self.assertEqual(anonymize(once, lang), once)


if __name__ == "__main__":
    unittest.main()
