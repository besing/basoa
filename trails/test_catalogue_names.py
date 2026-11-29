from django.test import SimpleTestCase
from trails.catalogue import display_name


class CatalogueNameTests(SimpleTestCase):
    def test_duplicate_municipality_source_title_is_cleaned(self):
        self.assertEqual(display_name('Turzioz/Trucios Turtzioz/Trucios'), 'Turtzioz/Trucios')

    def test_distinct_bilingual_place_names_are_preserved(self):
        name = 'Bilbao/Bilbo Donostia/San Sebastián'
        self.assertEqual(display_name(name), name)
