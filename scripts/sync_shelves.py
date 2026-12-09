import base64
import json
import os
import re
import ssl
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import certifi

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = REPO_ROOT / "data" / "shelves.json"
SHELF_IMAGES_DIR = REPO_ROOT / "images" / "shelves"

# Replace with your Letterboxd username or set LETTERBOXD_USERNAME in your environment
LETTERBOXD_USERNAME = os.environ.get("LETTERBOXD_USERNAME", "alainacrotty")

SSL_CTX = ssl.create_default_context(cafile=certifi.where())


def fetch_bytes(url: str, headers: dict | None = None, data: bytes | None = None, timeout: int = 20) -> bytes:
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def download_to_jpg(url: str, dest: Path) -> str:
    if not url:
        return ""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(".tmp")
    tmp_path.write_bytes(fetch_bytes(url, timeout=20))

    subprocess.run(
        ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "84", str(tmp_path), "--out", str(dest)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    tmp_path.unlink(missing_ok=True)
    return str(dest.relative_to(REPO_ROOT))


def parse_letterboxd_item(item: ET.Element) -> dict:
    raw_title = (item.findtext("title") or "Recent Film").strip()
    link = (item.findtext("link") or "https://letterboxd.com/").strip()
    pub_date = (item.findtext("pubDate") or "").strip()

    rating_match = re.search(r"-\s*([★½]+)\s*$", raw_title)
    rating = rating_match.group(1).strip() if rating_match else ""
    without_rating = re.sub(r"\s*-\s*[★½]+\s*$", "", raw_title).strip()

    year_match = re.search(r",\s*(\d{4})\s*$", without_rating)
    year = year_match.group(1) if year_match else ""
    title = re.sub(r",\s*\d{4}\s*$", "", without_rating).strip() or raw_title

    desc_html = item.findtext("description") or ""
    poster_match = re.search(r'<img[^>]+src="([^"]+)"', desc_html)
    poster_url = poster_match.group(1) if poster_match else ""

    local_cover = ""
    if poster_url:
        try:
            local_cover = download_to_jpg(poster_url, SHELF_IMAGES_DIR / "last-film.jpg")
        except Exception as exc:
            print(f"Note: Could not download Letterboxd poster ({exc})")

    watched_date = ""
    if pub_date:
        try:
            parsed_dt = datetime.strptime(pub_date[:25].strip(), "%a, %d %b %Y %H:%M:%S")
            watched_date = parsed_dt.strftime("%b %d, %Y")
        except ValueError:
            watched_date = pub_date[:16]

    return {
        "title": title,
        "year": year,
        "watched_date": watched_date or datetime.now().strftime("%b %d, %Y"),
        "rating": rating,
        "cover": local_cover,
        "url": link,
    }


def fetch_latest_letterboxd(username: str) -> dict | None:
    if not username or username == "your_letterboxd_username":
        return None
    xml_data = fetch_bytes(f"https://letterboxd.com/{username}/rss/", timeout=20)
    root = ET.fromstring(xml_data)
    first_item = root.find("./channel/item")
    if first_item is None:
        return None
    return parse_letterboxd_item(first_item)


def refresh_spotify_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }).encode("utf-8")
    raw = fetch_bytes(
        "https://accounts.spotify.com/api/token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data=body,
        timeout=20,
    )
    payload = json.loads(raw.decode("utf-8"))
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"Spotify token response missing access_token: {payload}")
    return token


def fetch_latest_spotify() -> dict | None:
    client_id = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("SPOTIFY_REFRESH_TOKEN", "").strip()

    if not (client_id and client_secret and refresh_token):
        print("Spotify env vars not set yet (SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN).")
        return None

    access_token = refresh_spotify_access_token(client_id, client_secret, refresh_token)
    raw = fetch_bytes(
        "https://api.spotify.com/v1/me/player/recently-played?limit=1",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=20,
    )
    data = json.loads(raw.decode("utf-8"))
    items = data.get("items") or []
    if not items:
        return None

    entry = items[0]
    track = entry.get("track") or {}
    track_name = track.get("name") or "Recent Track"
    artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []) if a.get("name"))
    album = track.get("album") or {}
    images = album.get("images") or []
    art_url = images[0]["url"] if images else ""
    track_url = ((track.get("external_urls") or {}).get("spotify")) or "https://open.spotify.com/"

    played_raw = entry.get("played_at") or ""
    played_label = ""
    if played_raw:
        try:
            dt = datetime.fromisoformat(played_raw.replace("Z", "+00:00"))
            played_label = dt.strftime("%b %d, %Y")
        except ValueError:
            played_label = played_raw[:10]

    context_obj = entry.get("context") or {}
    context_type = (context_obj.get("type") or "").capitalize()
    context_label = " · ".join(p for p in [artists, context_type] if p)

    local_cover = ""
    if art_url:
        try:
            local_cover = download_to_jpg(art_url, SHELF_IMAGES_DIR / "last-music.jpg")
        except Exception as exc:
            print(f"Note: Could not download Spotify artwork ({exc})")

    return {
        "title": track_name,
        "context": context_label,
        "played_at": played_label or datetime.now().strftime("%b %d, %Y"),
        "cover": local_cover,
        "url": track_url,
    }


def main() -> None:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}

    film = fetch_latest_letterboxd(LETTERBOXD_USERNAME) or existing.get("film") or {
        "title": "Latest Screening",
        "year": "",
        "watched_date": "",
        "rating": "",
        "cover": "",
        "url": "https://letterboxd.com/",
    }

    music = fetch_latest_spotify() or existing.get("music") or {
        "title": "Last Played Track",
        "context": "Spotify queue pending setup",
        "played_at": "",
        "cover": "",
        "url": "https://open.spotify.com/",
    }

    payload = {
        "updated_at": datetime.now().strftime("%b %d, %Y"),
        "film": film,
        "music": music,
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {OUT_JSON} | Film: {film.get('title')} | Music: {music.get('title')}")


if __name__ == "__main__":
    main()
