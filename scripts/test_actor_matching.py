import io
import unittest
from unittest.mock import Mock, call, patch

from export import remote_notes
from tmdb import TMDB


class ActorMatchingTests(unittest.TestCase):
    def setUp(self):
        self.tmdb = TMDB("test-key")
        self.title = "Игра в правду"
        self.movie = {"id": 1, "media_type": "movie", "title": self.title, "release_date": "2013-01-01"}
        self.other = {**self.movie, "id": 2, "original_title": self.title}
        self.results = [self.other, self.movie, self.movie]
        self.details = {
            "movie/1": {"runtime": 90, "credits": {"cast": [
                {"name": "Актёр 1"}, {"name": "Актёр 2"},
                {"name": "Гоша Куценко", "original_name": "Gosha Kutsenko"},
                {"name": "Дмитрий Марьянов"},
            ]}},
            "movie/2": {"runtime": 109, "credits": {"cast": [{"name": "Другой актёр"}]}},
        }
        self.tmdb.request = Mock(side_effect=self.respond)

    def respond(self, path, **params):
        if path == "search/multi":
            return {"results": self.results}
        return self.details[path]

    def detail_paths(self):
        return [c.args[0] for c in self.tmdb.request.call_args_list if c.args[0] != "search/multi"]

    def test_actor_outside_first_two_breaks_title_collision_and_details_are_reused(self):
        result = self.tmdb.metadata(self.title, 2013, actors=["  ГОША   Куценко "])
        self.assertEqual(result["Длительность"], 90)
        for path in self.details:
            self.assertEqual(self.tmdb.request.call_args_list.count(call(path, append_to_response="credits")), 1)

    def test_actor_cannot_override_year_or_format(self):
        self.other["release_date"] = "2012-01-01"
        self.results.append({"media_type": "tv", "name": self.title, "id": 3, "first_air_date": "2013-02-01"})
        self.assertIsNone(self.tmdb.metadata(self.title + " (2013)", format_name="Фильм", actors="Другой актёр"))
        self.assertEqual(self.detail_paths(), ["movie/1"])

    def test_all_entered_names_must_match_one_cast(self):
        result = self.tmdb.metadata(self.title, actors="Gosha Kutsenko, Дмитрий Марьянов")
        self.assertEqual(result["Длительность"], 90)
        self.assertIsNone(self.tmdb.metadata(self.title, actors=["Гоша Куценко", "Другой актёр"]))

    def test_identical_names_and_year_need_an_actor_to_choose(self):
        self.other.pop("original_title")
        self.assertIsNone(self.tmdb.metadata(self.title, 2013))
        self.assertEqual(self.detail_paths(), [])
        result = self.tmdb.metadata(self.title, 2013, actors=["Гоша Куценко"])
        self.assertEqual(result["Длительность"], 90)

    def test_actor_shared_by_two_candidates_remains_ambiguous(self):
        self.details["movie/2"]["credits"]["cast"].append({"name": "Гоша Куценко"})
        self.assertIsNone(self.tmdb.metadata(self.title, actors=["Гоша Куценко"]))

    def test_no_actor_keeps_existing_title_ranking(self):
        self.assertEqual(self.tmdb.metadata(self.title, actors=[])["Длительность"], 109)
        self.assertEqual(self.detail_paths(), ["movie/2"])

    def test_series_uses_cast_from_all_seasons(self):
        self.results = [{"media_type": "tv", "id": 3, "name": self.title, "first_air_date": "2013-04-02"}]
        self.details["tv/3"] = {
            "episode_run_time": [42],
            "credits": {"crew": [{"job": "Director", "name": "Режиссёр"}]},
            "aggregate_credits": {"cast": [{"name": "Пётр Иванов"}]},
        }
        result = self.tmdb.metadata(self.title, 2013, "Сериал", actors="Петр Иванов")
        self.assertEqual(result["Длительность"], 42)
        self.tmdb.request.assert_called_with("tv/3", append_to_response="credits,aggregate_credits")


class ObsidianActorTests(unittest.TestCase):
    @patch.dict("os.environ", {"WEBDAV_URL": "https://example.org/", "WEBDAV_USERNAME": "test", "WEBDAV_PASSWORD": "test"})
    def test_webdav_preserves_actor_and_skips_complete_note(self):
        listing = b'<multistatus xmlns="DAV:"><response><href>/Film.md</href></response></multistatus>'
        for key in ("Актёры", "Актеры"):
            with self.subTest(key=key):
                note = f'---\nГод: 2013\nФормат: Фильм\n{key}:\n  - Гоша Куценко\nОценка: 9\n---\nМои заметки'
                tmdb = Mock()
                tmdb.metadata.return_value = {"Актёры": ["Другой актёр"], "Жанр": "Комедия",
                                              "Режиссёр": "Виктор Шамиров", "Длительность": 90,
                                              "Постер": "https://example.org/poster.jpg"}

                def response(data):
                    stream = io.BytesIO(data)
                    stream.headers = {"ETag": '"1"'}
                    return stream

                with patch("export.urlopen", side_effect=[response(listing), response(note.encode()),
                                                          response(note.encode()), response(b"")]) as requests:
                    [(_, updated)] = remote_notes(tmdb)
                    tmdb.metadata.assert_called_once_with("Film", 2013, "Фильм", actors=["Гоша Куценко"])
                    self.assertIn(f"{key}:\n  - Гоша Куценко\nОценка: 9", updated)
                    self.assertTrue(updated.endswith("Мои заметки"))
                    self.assertEqual(requests.call_args.args[0].data, updated.encode())
                tmdb.reset_mock()
                with patch("export.urlopen", side_effect=[response(listing), response(updated.encode())]):
                    self.assertEqual(list(remote_notes(tmdb)), [("Film", updated)])
                    tmdb.metadata.assert_not_called()


if __name__ == "__main__":
    unittest.main()
