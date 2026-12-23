import unittest

from tmdb import choose_match


class TitleMatchingTests(unittest.TestCase):
    def setUp(self):
        self.original = {
            "id": 20871,
            "media_type": "movie",
            "title": "Джентльмены удачи",
            "release_date": "1971-12-13",
        }
        self.remake = {
            "id": 164013,
            "media_type": "movie",
            "title": "Джентльмены, удачи!",
            "release_date": "2012-12-26",
        }

    def test_exact_title_distinguishes_original_and_remake(self):
        results = [self.remake, self.original, self.original]
        self.assertEqual(choose_match("Джентльмены удачи", None, None, results), self.original)
        self.assertEqual(choose_match("Джентльмены, удачи!", None, None, results), self.remake)

    def test_explicit_year_takes_precedence(self):
        self.assertEqual(choose_match("Джентльмены удачи", 2012, None, [self.original, self.remake]), self.remake)

    def test_same_exact_title_remains_ambiguous(self):
        same_title = {**self.remake, "title": self.original["title"]}
        self.assertIsNone(choose_match("Джентльмены удачи", None, None, [self.original, same_title]))

    def test_missing_punctuation_can_still_match_unique_candidate(self):
        self.assertEqual(choose_match("Джентльмены удачи", None, None, [self.remake]), self.remake)


if __name__ == "__main__":
    unittest.main()
