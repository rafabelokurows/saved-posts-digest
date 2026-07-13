"""Compute all-time and since-last-run digests into data/summary.json."""
import json
import os
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

DATA_DIR = Path("data")
POSTS_PATH = DATA_DIR / "posts.json"
RUNS_PATH = DATA_DIR / "runs.json"
SUMMARY_PATH = DATA_DIR / "summary.json"
MODEL = "llama-3.3-70b-versatile"


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def tag_frequency(posts):
    counter = Counter()
    for post in posts:
        counter.update(post.get("tags") or [])
    return dict(counter.most_common())


def top_accounts(posts, limit=10):
    counter = Counter(post["username"] for post in posts)
    return dict(counter.most_common(limit))


def narrative(client, prompt):
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "You write a short, warm, one-paragraph narrative (2-4 sentences) "
                "characterizing a personal Instagram saved-posts archive, based on the given "
                "stats and summaries. Plain, active voice, second person ('your archive'). "
                "No preamble, just the paragraph.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.5,
    )
    return response.choices[0].message.content.strip()


def build_all_time(client, posts):
    tags = tag_frequency(posts)
    accounts = top_accounts(posts)
    summaries = [p["summary"] for p in posts if p.get("summary")][:60]
    prompt = (
        f"Total posts: {len(posts)}\n"
        f"Tag frequency: {tags}\n"
        f"Top accounts: {accounts}\n"
        f"Sample of post summaries:\n- " + "\n- ".join(summaries)
    )
    return {
        "total_posts": len(posts),
        "tag_frequency": tags,
        "top_accounts": accounts,
        "narrative": narrative(client, prompt),
    }


def build_since_last_run(client, posts, run_timestamp):
    recent = [p for p in posts if p.get("ingested_run") == run_timestamp]
    if not recent:
        return None
    summaries = [p["summary"] for p in recent if p.get("summary")]
    tags = tag_frequency(recent)
    prompt = (
        f"New posts this run: {len(recent)}\n"
        f"Tags seen: {tags}\n"
        f"Summaries:\n- " + "\n- ".join(summaries)
    )
    return {
        "run_timestamp": run_timestamp,
        "new_count": len(recent),
        "narrative": narrative(client, prompt),
    }


def main():
    posts = list(load_json(POSTS_PATH, {}).values())
    runs = load_json(RUNS_PATH, [])

    if not posts:
        print("No posts found. Run fetch_saved.py first.")
        return

    client = Groq(api_key=os.environ["GROQ_API_KEY"])

    summary = {"all_time": build_all_time(client, posts)}

    if runs:
        latest_run = runs[-1]["timestamp"]
        since = build_since_last_run(client, posts, latest_run)
        if since:
            summary["since_last_run"] = since

    save_json(SUMMARY_PATH, summary)
    print(f"Digest written to {SUMMARY_PATH}")
    print(f"All-time: {summary['all_time']['total_posts']} posts")
    if "since_last_run" in summary:
        print(f"Since last run: {summary['since_last_run']['new_count']} new posts")


if __name__ == "__main__":
    main()
