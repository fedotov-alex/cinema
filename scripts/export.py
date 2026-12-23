import argparse
import base64
import json
import os
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import yaml


def read_record(name, content):
    lines = content.lstrip("\ufeff").splitlines()
    if not lines or lines[0] != "---":
        return None
    try:
        end = lines.index("---", 1)
    except ValueError:
        return None
    properties = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(properties, dict):
        return None
    rating = properties.get("Оценка")
    try:
        rating = float(str(rating).replace(",", ".")) if rating is not None and rating != "" else None
    except ValueError:
        rating = None
    actors = properties.get("Актёры") or properties.get("Актеры") or []
    if isinstance(actors, str):
        actors = [actors]
    return {
        "title": name,
        "rating": rating,
        "year": properties.get("Год"),
        "format": properties.get("Формат", ""),
        "genre": properties.get("Жанр", ""),
        "director": properties.get("Режиссёр") or properties.get("Режиссер") or "",
        "duration": properties.get("Длительность"),
        "actors": actors,
        "poster": properties.get("Постер", ""),
    }


def remote_notes():
    root = os.environ["WEBDAV_URL"].rstrip("/") + "/"
    if urlsplit(root).scheme != "https":
        raise ValueError("WEBDAV_URL must use HTTPS")
    credentials = f'{os.environ["WEBDAV_USERNAME"]}:{os.environ["WEBDAV_PASSWORD"]}'
    auth = "Basic " + base64.b64encode(credentials.encode()).decode()

    def request(url, method="GET", headers=None, data=None):
        if urlsplit(url).netloc != urlsplit(root).netloc:
            raise ValueError("Unexpected WebDAV host")
        req = Request(url, method=method, headers={"Authorization": auth, **(headers or {})}, data=data)
        with urlopen(req, timeout=30) as response:
            return response.read()

    listing = request(root, "PROPFIND", {"Depth": "1", "Content-Type": "application/xml"},
                      b'<propfind xmlns="DAV:"><prop><resourcetype/></prop></propfind>')
    for item in ET.fromstring(listing).findall("{DAV:}response"):
        href = item.findtext("{DAV:}href")
        if not href:
            continue
        url = urljoin(root, href)
        name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        if name.lower().endswith(".md"):
            yield name[:-3], request(url).decode("utf-8-sig")


def local_notes(folder):
    for path in sorted(folder.glob("*.md")):
        yield path.stem, path.read_text(encoding="utf-8-sig")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", type=Path)
    parser.add_argument("--output", type=Path, default=Path("site/movies.json"))
    args = parser.parse_args()
    notes = local_notes(args.local) if args.local else remote_notes()
    movies = [record for name, content in notes if (record := read_record(name, content))]
    if not movies:
        raise RuntimeError("No movies found; refusing to publish an empty library")
    movies.sort(key=lambda movie: movie["title"].casefold())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(movies, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(movies)} movies")


if __name__ == "__main__":
    main()
