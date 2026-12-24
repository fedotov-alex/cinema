import argparse
import base64
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import yaml
from tmdb import TMDB


FIELDS = ("Год", "Формат", "Жанр", "Режиссёр", "Длительность", "Актёры", "Постер")
ALTERNATES = {"Режиссёр": "Режиссер", "Актёры": "Актеры"}


def parse_properties(content):
    match = re.match(r"\A(?:\ufeff)?---\r?\n(.*?)\r?\n---(?=\r?\n|\Z)", content, re.S)
    if not match:
        return None, {}
    try:
        properties = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        return None, {}
    return (match, properties) if isinstance(properties, dict) else (None, {})


def missing(value):
    return value is None or value == "" or value == []


def property_value(properties, key):
    value = properties.get(key)
    if missing(value) and key in ALTERNATES:
        return properties.get(ALTERNATES[key])
    return value


def enrichment_warning(message):
    if os.environ.get("GITHUB_ACTIONS"):
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::warning::{escaped}")
    else:
        print(message)


def fill_properties(content, metadata):
    match, properties = parse_properties(content)
    if not match:
        newline = "\r\n" if "\r\n" in content else "\n"
        if re.match(r"\A---\r?\n---(?=\r?\n|\Z)", content):
            content = content.replace("---" + newline + "---", "---" + newline + newline + "---", 1)
        elif content.startswith("---"):
            return content
        else:
            content = "---" + newline + newline + "---" + newline + content
        return fill_properties(content, metadata)
    body = match.group(1)
    newline = "\r\n" if "\r\n" in content else "\n"
    for key in FIELDS:
        alternate = ALTERNATES.get(key)
        if not missing(property_value(properties, key)):
            continue
        value = metadata.get(key)
        if missing(value):
            continue
        actual_key = alternate if alternate in properties and key not in properties else key
        line = f"{actual_key}: {json.dumps(value, ensure_ascii=False)}"
        pattern = re.compile(r"(?m)^" + re.escape(actual_key) + r":[ \t]*[^\r\n]*")
        if pattern.search(body):
            body = pattern.sub(lambda _: line, body, count=1)
        else:
            body += (newline if body else "") + line
    return content[:match.start(1)] + body + content[match.end(1):]


def read_record(name, content):
    _, properties = parse_properties(content)
    rating = properties.get("Оценка")
    try:
        rating = float(str(rating).replace(",", ".")) if rating is not None and rating != "" else None
    except ValueError:
        rating = None
    actors = property_value(properties, "Актёры") or []
    if isinstance(actors, str):
        actors = [actors]
    return {
        "title": name,
        "rating": rating,
        "year": properties.get("Год"),
        "format": properties.get("Формат", ""),
        "genre": properties.get("Жанр", ""),
        "director": property_value(properties, "Режиссёр") or "",
        "duration": properties.get("Длительность"),
        "actors": actors,
        "poster": properties.get("Постер", ""),
    }


def remote_notes(tmdb=None):
    parsed = urlsplit(os.environ["WEBDAV_URL"].rstrip("/") + "/")
    root = urlunsplit(parsed._replace(path=quote(parsed.path, safe="/%")))
    if urlsplit(root).scheme != "https":
        raise ValueError("WEBDAV_URL must use HTTPS")
    credentials = f'{os.environ["WEBDAV_USERNAME"]}:{os.environ["WEBDAV_PASSWORD"]}'
    auth = "Basic " + base64.b64encode(credentials.encode()).decode()

    def request(url, method="GET", headers=None, data=None):
        if urlsplit(url).netloc != urlsplit(root).netloc:
            raise ValueError("Unexpected WebDAV host")
        req = Request(url, method=method, headers={"Authorization": auth, **(headers or {})}, data=data)
        with urlopen(req, timeout=30) as response:
            return response.read(), response.headers

    listing, _ = request(root, "PROPFIND", {"Depth": "1", "Content-Type": "application/xml"},
                         b'<propfind xmlns="DAV:"><prop><resourcetype/></prop></propfind>')
    for item in ET.fromstring(listing).findall("{DAV:}response"):
        href = item.findtext("{DAV:}href")
        if not href:
            continue
        url = urljoin(root, href)
        name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        if name.lower().endswith(".md"):
            raw, headers = request(url)
            content = raw.decode("utf-8-sig")
            if tmdb:
                _, properties = parse_properties(content)
                if any(missing(property_value(properties, field)) for field in FIELDS):
                    try:
                        metadata = tmdb.metadata(
                            name[:-3], properties.get("Год"), properties.get("Формат"),
                            actors=property_value(properties, "Актёры"),
                        )
                    except (HTTPError, URLError, TimeoutError, ValueError) as error:
                        # Do not log request URLs: they contain the TMDB API key.
                        reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
                        enrichment_warning(f"TMDB lookup failed for {name}: {reason}")
                        yield name[:-3], content
                        continue
                    if metadata:
                        updated = fill_properties(content, metadata)
                        etag = headers.get("ETag")
                        if updated != content and etag and not etag.startswith("W/"):
                            # Re-read before writing and require the current version.
                            latest, latest_headers = request(url)
                            if latest == raw and latest_headers.get("ETag") == etag:
                                try:
                                    request(url, "PUT", {"If-Match": etag, "Content-Type": "text/markdown; charset=utf-8"},
                                            (("\ufeff" if raw.startswith(b"\xef\xbb\xbf") else "") + updated).encode("utf-8"))
                                    content = updated
                                    print(f"Enriched {name}")
                                except HTTPError as error:
                                    enrichment_warning(f"Skipped updating {name}: HTTP {error.code}")
                            else:
                                enrichment_warning(f"Skipped updating {name}: note changed during lookup")
                                content = latest.decode("utf-8-sig")
                        elif updated != content:
                            enrichment_warning(f"Skipped updating {name}: no strong ETag")
                    else:
                        enrichment_warning(f"No unambiguous TMDB match for {name}")
            yield name[:-3], content


def local_notes(folder):
    for path in sorted(folder.glob("*.md")):
        yield path.stem, path.read_text(encoding="utf-8-sig")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", type=Path)
    parser.add_argument("--output", type=Path, default=Path("site/movies.json"))
    args = parser.parse_args()
    api_key = os.environ.get("TMDB_API_KEY")
    if not args.local:
        print("TMDB enrichment enabled" if api_key else "::warning::TMDB_API_KEY is missing; enrichment is disabled")
    notes = local_notes(args.local) if args.local else remote_notes(TMDB(api_key) if api_key else None)
    movies = [record for name, content in notes if (record := read_record(name, content))]
    if not movies:
        raise RuntimeError("No movies found; refusing to publish an empty library")
    movies.sort(key=lambda movie: movie["title"].casefold())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(movies, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(movies)} movies")


if __name__ == "__main__":
    main()
