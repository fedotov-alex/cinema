import io
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tmdb import TMDB, choose_match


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

    def test_original_title_distinguishes_localized_title_collision(self):
        original = {**self.original, "original_title": self.original["title"]}
        remake = {**self.remake, "title": self.original["title"], "original_title": self.remake["title"]}
        self.assertEqual(choose_match(original["title"], None, None, [remake, original]), original)

    def test_explicit_year_takes_precedence(self):
        self.assertEqual(choose_match("Джентльмены удачи", 2012, None, [self.original, self.remake]), self.remake)

    def test_same_exact_title_remains_ambiguous(self):
        same_title = {**self.remake, "title": self.original["title"]}
        self.assertIsNone(choose_match("Джентльмены удачи", None, None, [self.original, same_title]))

    def test_missing_punctuation_can_still_match_unique_candidate(self):
        self.assertEqual(choose_match("Джентльмены удачи", None, None, [self.remake]), self.remake)


class AuthenticationTests(unittest.TestCase):
    def test_api_key_uses_query_parameter(self):
        with patch("tmdb.urlopen", return_value=io.BytesIO(b"{}")) as urlopen:
            TMDB("test-key").request("search/multi", query="Film")
        request = urlopen.call_args.args[0]
        self.assertEqual(parse_qs(urlsplit(request.full_url).query)["api_key"], ["test-key"])
        self.assertIsNone(request.get_header("Authorization"))

    def test_read_access_token_uses_bearer_header(self):
        for token in ("header.payload.signature", "Bearer header.payload.signature"):
            with self.subTest(token=token), patch("tmdb.urlopen", return_value=io.BytesIO(b"{}")) as urlopen:
                TMDB(token).request("search/multi", query="Film")
                request = urlopen.call_args.args[0]
                self.assertEqual(request.get_header("Authorization"), "Bearer header.payload.signature")
                self.assertNotIn("api_key", parse_qs(urlsplit(request.full_url).query))


if __name__ == "__main__":
    unittest.main()
