"""Fetch Instagram saved posts incrementally into data/posts.json."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from instagrapi import Client

load_dotenv()

DATA_DIR = Path("data")
MEDIA_DIR = DATA_DIR / "media"
POSTS_PATH = DATA_DIR / "posts.json"
RUNS_PATH = DATA_DIR / "runs.json"
SESSION_PATH = Path("ig_session.json")


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def get_client():
    cl = Client()
    if SESSION_PATH.exists():
        cl.load_settings(SESSION_PATH)
    cl.login_by_sessionid(os.environ["IG_SESSIONID"])
    cl.dump_settings(SESSION_PATH)
    return cl


def download_thumbnail(cl, media, pk):
    thumb_path = MEDIA_DIR / f"{pk}.jpg"
    if thumb_path.exists():
        return thumb_path.as_posix()
    url = None
    if media.thumbnail_url:
        url = str(media.thumbnail_url)
    elif media.resources:
        url = str(media.resources[0].thumbnail_url)
    if not url:
        return None
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    thumb_path.write_bytes(resp.content)
    return thumb_path.as_posix()


def main():
    posts = load_json(POSTS_PATH, {})
    runs = load_json(RUNS_PATH, [])

    cl = get_client()
    account = cl.account_info()
    print(f"Logged in as {account.username}")

    collections = cl.collections()
    all_posts_collection = next(
        (c for c in collections if c.name == "All posts"), collections[0]
    )
    saved = cl.collection_medias(all_posts_collection.id, amount=200)
    print(f"Fetched {len(saved)} saved medias from Instagram")

    run_timestamp = datetime.now(timezone.utc).isoformat()
    new_count = 0

    for media in saved:
        pk = str(media.pk)
        if pk in posts:
            continue
        thumbnail = download_thumbnail(cl, media, pk)
        posts[pk] = {
            "pk": pk,
            "platform": "instagram",
            "code": media.code,
            "url": f"https://www.instagram.com/p/{media.code}/",
            "username": media.user.username,
            "profile_url": f"https://www.instagram.com/{media.user.username}/",
            "caption": media.caption_text or "",
            "media_type": media.media_type,
            "taken_at": media.taken_at.isoformat() if media.taken_at else None,
            "thumbnail": thumbnail,
            "tags": [],
            "summary": None,
            "ingested_run": run_timestamp,
        }
        new_count += 1

    if new_count:
        runs.append({"timestamp": run_timestamp, "new_count": new_count})

    save_json(POSTS_PATH, posts)
    save_json(RUNS_PATH, runs)

    print(f"New posts added: {new_count}")
    print(f"Total posts in archive: {len(posts)}")


if __name__ == "__main__":
    main()
