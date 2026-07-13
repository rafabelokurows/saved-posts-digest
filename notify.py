"""Email the since-last-run digest via Gmail SMTP."""
import html
import json
import os
import smtplib
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DATA_DIR = Path("data")
SUMMARY_PATH = DATA_DIR / "summary.json"
POSTS_PATH = DATA_DIR / "posts.json"
RUNS_PATH = DATA_DIR / "runs.json"
RECIPIENT = "rafabelokurows@gmail.com"


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def new_posts(posts, runs):
    if not runs:
        return []
    latest_run = runs[-1]["timestamp"]
    return [p for p in posts.values() if p.get("ingested_run") == latest_run]


def build_text_body(all_time, since, posts):
    if since:
        body = (
            f"{since['new_count']} new post(s) since last run.\n\n"
            f"{since['narrative']}\n\n"
        )
        for p in posts:
            tags = ", ".join(p.get("tags") or []) or "no tags"
            body += f"- @{p['username']} ({tags}) -> {p['url']}\n"
        body += f"\nTotal posts in archive: {all_time.get('total_posts', 0)}"
    else:
        body = f"No new posts this run.\n\nTotal posts in archive: {all_time.get('total_posts', 0)}"
    return body


def build_html_body(all_time, since, posts):
    if not since:
        return (
            f"<p>No new posts this run.</p>"
            f"<p>Total posts in archive: {all_time.get('total_posts', 0)}</p>"
        ), []

    rows = []
    images = []
    for p in posts:
        pk = p["pk"]
        tags = ", ".join(html.escape(t) for t in (p.get("tags") or [])) or "no tags"
        thumb_path = Path(p["thumbnail"]) if p.get("thumbnail") else None
        img_tag = ""
        if thumb_path and thumb_path.exists():
            cid = f"post-{pk}"
            images.append((cid, thumb_path))
            img_tag = f'<img src="cid:{cid}" width="120" style="border-radius:6px;display:block;margin-bottom:6px;">'
        rows.append(
            f'<div style="display:inline-block;vertical-align:top;width:120px;margin:0 12px 16px 0;font-size:12px;">'
            f"{img_tag}"
            f'<div>@{html.escape(p["username"])} &middot; {tags}</div>'
            f'<div><a href="{p["url"]}">view post</a></div>'
            f"</div>"
        )

    body_html = (
        f"<p>{since['new_count']} new post(s) since last run.</p>"
        f"<p>{html.escape(since['narrative'])}</p>"
        + '<div style="white-space:normal;">' + "".join(rows) + "</div>"
        + f"<p>Total posts in archive: {all_time.get('total_posts', 0)}</p>"
    )
    return body_html, images


def send(subject, text_body, html_body, images):
    sender = os.environ["GMAIL_ADDRESS"]
    password = os.environ["GMAIL_APP_PASSWORD"]

    msg = MIMEMultipart("related")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = RECIPIENT

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text_body, "plain"))
    alt.attach(MIMEText(html_body, "html"))
    msg.attach(alt)

    for cid, path in images:
        img = MIMEImage(path.read_bytes())
        img.add_header("Content-ID", f"<{cid}>")
        img.add_header("Content-Disposition", "inline", filename=path.name)
        msg.attach(img)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(sender, password)
        server.sendmail(sender, [RECIPIENT], msg.as_string())


def main():
    summary = load_json(SUMMARY_PATH, {})
    if not summary:
        print("No summary found. Run digest.py first.")
        return

    posts = load_json(POSTS_PATH, {})
    runs = load_json(RUNS_PATH, [])
    all_time = summary.get("all_time", {})
    since = summary.get("since_last_run")
    posts_in_run = new_posts(posts, runs)

    subject = (
        f"IG Saved Digest — {since['new_count']} new" if since else "IG Saved Digest — no new posts"
    )
    text_body = build_text_body(all_time, since, posts_in_run)
    html_body, images = build_html_body(all_time, since, posts_in_run)

    try:
        send(subject, text_body, html_body, images)
    except Exception as exc:
        print(f"Failed to send email: {exc}")
        raise SystemExit(1)

    print(f"Sent: {subject}")


if __name__ == "__main__":
    main()
