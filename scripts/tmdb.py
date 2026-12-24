import json
import re
import unicodedata
from difflib import SequenceMatcher
from functools import cache
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GENRES = {
    28: "Боевик", 10759: "Боевик", 12: "Приключения", 16: "Мультфильм",
    35: "Комедия", 80: "Криминал", 99: "Документальный", 18: "Драма",
    10751: "Семейный", 14: "Фэнтези", 36: "Исторический", 27: "Ужасы",
    10402: "Музыкальный", 9648: "Детектив", 10749: "Мелодрама",
    878: "Фантастика", 10765: "Фантастика", 53: "Триллер",
    10752: "Военный", 10768: "Военный", 37: "Вестерн",
}


def exact_title(title):
    text = unicodedata.normalize("NFKC", str(title)).casefold().replace("ё", "е")
    return " ".join(text.split())


def normalize(title):
    text = exact_title(title)
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def actor_names(actors):
    if isinstance(actors, str):
        actors = re.split(r"[,;]", actors)
    names = {normalize(name) for name in actors or [] if isinstance(name, str)}
    names.discard("")
    return names


def cast_matches(actors, details):
    names = set()
    for section in ("credits", "aggregate_credits"):
        for person in (details.get(section) or {}).get("cast") or []:
            for field in ("name", "original_name"):
                if person.get(field):
                    names.add(normalize(person[field]))
    return actors.issubset(names)


def choose_match(title, year, expected_type, results, *, matches_cast=None):
    normalized = normalize(title)
    if not normalized:
        return None
    literal = exact_title(title)
    scored = {}
    for candidate in results:
        kind = candidate.get("media_type")
        if kind not in {"movie", "tv"} or expected_type and kind != expected_type:
            continue
        date = candidate.get("release_date") or candidate.get("first_air_date") or ""
        if year and date[:4] != str(year):
            continue
        names = [candidate.get(key) for key in ("title", "name", "original_title", "original_name")]
        variants = [normalize(name) for name in names if name]
        if not variants:
            continue
        score = max(SequenceMatcher(None, normalized, variant).ratio() for variant in variants)
        # A sequel number must not be silently matched to a different installment.
        digits = re.findall(r"\b\d+\b", normalized)
        if digits and not any(re.findall(r"\b\d+\b", variant) == digits for variant in variants):
            continue
        if score < 0.88:
            continue
        key = (kind, candidate["id"])
        exact = any(exact_title(name) == literal for name in names if name)
        exact_original = any(exact_title(name) == literal for name in names[2:] if name)
        # A localized title can collide with another film's original title.
        priority = 2 if exact_original else 1 if exact else 0
        if key not in scored or (priority, score) > scored[key][:2]:
            scored[key] = (priority, score, candidate)
    ranked = sorted(scored.values(), key=lambda entry: entry[:2], reverse=True)
    if matches_cast is not None:
        # A supplied cast is a constraint, even if a different title ranks higher.
        selected = None
        for _, _, candidate in ranked:
            if matches_cast(candidate):
                if selected is not None:
                    return None
                selected = candidate
        return selected
    if not ranked:
        return None
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0] and ranked[0][1] - ranked[1][1] < 0.06:
        return None
    return ranked[0][2]


class TMDB:
    def __init__(self, api_key):
        self.api_key = api_key.strip()

    def request(self, path, **parameters):
        headers = {"Accept": "application/json"}
        if self.api_key.lower().startswith("bearer "):
            headers["Authorization"] = self.api_key
        elif self.api_key.count(".") == 2:
            headers["Authorization"] = "Bearer " + self.api_key
        else:
            parameters["api_key"] = self.api_key
        query = urlencode({"language": "ru-RU", **parameters})
        request = Request("https://api.themoviedb.org/3/" + path + "?" + query, headers=headers)
        with urlopen(request, timeout=20) as response:
            return json.load(response)

    def metadata(self, title, year=None, format_name=None, actors=None):
        expected = None
        if format_name in {"Фильм", "Мультфильм"}:
            expected = "movie"
        elif format_name and ("сериал" in format_name.lower() or format_name == "Шоу"):
            expected = "tv"
        suffix = re.search(r"\s+\((19\d{2}|20\d{2})\)\s*$", title)
        if suffix:
            year = year or suffix.group(1)
            title = title[:suffix.start()]
        title = title.strip()
        if not title:
            return None
        queries = dict.fromkeys([title, normalize(title)])
        results = []
        for query in queries:
            results.extend(self.request("search/multi", query=query, include_adult="false").get("results", []))
        requested = actor_names(actors)

        @cache
        def get_details(kind, tmdb_id):
            sections = "credits,aggregate_credits" if requested and kind == "tv" else "credits"
            return self.request(f"{kind}/{tmdb_id}", append_to_response=sections)

        def matches_cast(candidate):
            return cast_matches(requested, get_details(candidate["media_type"], candidate["id"]))

        match = choose_match(title, year, expected, results, matches_cast=matches_cast if requested else None)
        if match is None:
            return None
        kind = match["media_type"]
        details = get_details(kind, match["id"])
        genres = details.get("genres") or []
        ids = {genre["id"] for genre in genres}
        credits = details.get("credits") or {}
        crew = credits.get("crew") or []
        cast = credits.get("cast") or []
        directors = [person["name"] for person in crew if person.get("job") == "Director" and person.get("name")]
        duration = details.get("runtime")
        if kind == "tv":
            duration = next(iter(details.get("episode_run_time") or []), None)
            if not directors or not duration:
                try:
                    episode = self.request(f"tv/{match['id']}/season/1/episode/1", append_to_response="credits")
                    episode_crew = (episode.get("credits") or {}).get("crew") or []
                    directors = directors or [person["name"] for person in episode_crew if person.get("job") == "Director" and person.get("name")]
                    duration = duration or episode.get("runtime")
                except Exception:
                    pass
        genre = next((GENRES[g["id"]] for g in genres if g["id"] in GENRES and g["id"] != 16), None)
        if not genre and 16 in ids:
            genre = "Мультфильм"
        format_value = ("Мультсериал" if 16 in ids else "Документальный сериал" if 99 in ids else "Сериал") if kind == "tv" else ("Мультфильм" if 16 in ids else "Фильм")
        date = details.get("release_date") or details.get("first_air_date") or ""
        poster = details.get("poster_path")
        return {
            "Год": date[:4] or None,
            "Формат": format_value,
            "Жанр": genre,
            "Режиссёр": ", ".join(dict.fromkeys(directors)) or None,
            "Длительность": duration or None,
            "Актёры": [person["name"] for person in cast if person.get("name")][:2] or None,
            "Постер": "https://image.tmdb.org/t/p/w342" + poster if poster else None,
        }
