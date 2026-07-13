"""Tag and summarize posts still missing a summary, via Groq (free tier)."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

DATA_DIR = Path("data")
POSTS_PATH = DATA_DIR / "posts.json"
MODEL = "llama-3.3-70b-versatile"

SYSTEM_PROMPT = """You tag and summarize Instagram posts for a personal saved-posts archive.
Given a caption and a pool of existing tags, return JSON with:
- "tags": a list of 0-3 short tag strings. Prefer reusing an existing tag from the pool when it fits; mint a new short tag (Title Case, 1-2 words) only when nothing in the pool fits.
- "summary": one short, plain sentence describing the post (max ~20 words).
Respond with JSON only, matching: {"tags": ["..."], "summary": "..."}"""


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def categorize_one(client, caption, tag_pool):
    user_prompt = (
        f"Existing tag pool: {sorted(tag_pool) if tag_pool else '(empty)'}\n\n"
        f"Caption:\n{caption[:1500] or '(no caption)'}"
    )
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    result = json.loads(response.choices[0].message.content)
    tags = result.get("tags") or []
    summary = result.get("summary") or ""
    if not isinstance(tags, list):
        tags = [str(tags)]
    tags = [str(t) for t in tags]
    summary = str(summary).strip()
    if not summary or len(tags) > 5 or any(len(t) > 40 for t in tags):
        raise ValueError(f"malformed model response: tags={tags!r} summary={summary!r}")
    return tags, summary


def fallback_summary(caption):
    caption = (caption or "").strip().replace("\n", " ")
    if not caption:
        return "No caption provided."
    return caption[:100] + ("..." if len(caption) > 100 else "")


def main():
    posts = load_json(POSTS_PATH, {})
    if not posts:
        print("No posts found. Run fetch_saved.py first.")
        return

    client = Groq(api_key=os.environ["GROQ_API_KEY"])

    tag_pool = set()
    for post in posts.values():
        tag_pool.update(post.get("tags") or [])

    pending = [p for p in posts.values() if p.get("summary") is None]
    print(f"Posts needing tags/summary: {len(pending)}")

    processed = 0
    for post in pending:
        try:
            tags, summary = categorize_one(client, post.get("caption", ""), tag_pool)
            post["tags"] = tags
            post["summary"] = summary
            tag_pool.update(tags)
        except Exception as exc:
            print(f"  post {post['pk']} failed ({exc}), falling back to 'Other'")
            post["tags"] = ["Other"]
            post["summary"] = fallback_summary(post.get("caption", ""))
        processed += 1
        if processed % 10 == 0:
            save_json(POSTS_PATH, posts)
            print(f"  ...{processed}/{len(pending)}")

    save_json(POSTS_PATH, posts)
    print(f"Categorized {processed} post(s). Tag pool size: {len(tag_pool)}")


if __name__ == "__main__":
    main()
