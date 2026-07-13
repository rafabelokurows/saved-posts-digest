# IG Saved Digest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a 4-stage local pipeline (`fetch_saved.py` → `categorize.py` → `digest.py` → `generate_html.py`) that turns an Instagram "Saved" collection into a single self-contained, filterable `dist/index.html` archive page, plus the supporting docs/config to run it weekly via cron/Task Scheduler or on demand.

**Architecture:** Each stage reads/writes flat JSON files under `data/` (idempotent, re-runnable). `instagrapi` fetches saved posts (session-cached login), Groq's free-tier Llama 3.3 70B tags/summarizes/narrates, and `generate_html.py` renders three hand-written templates (`templates/index.html.jinja`, `style.css`, `app.js`) into one self-contained `dist/index.html` with all post/summary data inlined as JSON — no server or build step needed to view it.

**Tech Stack:** Python 3.11+, `instagrapi`, `groq`, `jinja2`, `python-dotenv`, `pytest`, `requests` (already a transitive dep, used directly for thumbnail downloads).

## Global Constraints

- Free tooling only: `instagrapi` (not paid scraping), Groq free tier (not paid LLM API), no paid infra — per spec §1.4 and §4.
- Single-user, local-only, no cloud hosting — per spec §1.3.
- Every pipeline stage must be independently runnable from the CLI and idempotent/re-runnable without duplicating work — per spec FR1, FR8, §2.1.
- `data/posts.json` schema is exactly the shape in spec §2.3, including the `platform` field (always `"instagram"` for now) — do not drop or rename fields.
- Partial failures degrade gracefully (fallback tag `"Other"` + truncated-caption summary), never crash the batch — per spec §1.6, §2.2.
- Final output is one self-contained `dist/index.html` (CSS + JS + data inlined) — no fetch() calls, works when opened directly via `file://` — per spec §1.5, §3.
- Design tokens, copy tone, and interaction rules (OR-logic tag filter, always-visible post/profile links, omit since-last-run block when empty, stamp motif) are fixed by spec §3 — implement them exactly, don't reinterpret.
- Never write "Prime Tag" or "PrimeTag" anywhere in code/docs/commits if the org name comes up — always "Primetag" (org-wide instruction, unrelated to this repo's content but binding on any text this session produces).

---

## File Structure

```
ig-saved-digest/
├── config.py                  # paths, env var names, constants (Task 1)
├── storage.py                 # load_json/save_json helpers (Task 1)
├── fetch_saved.py             # Stage 1 (Task 2)
├── categorize.py              # Stage 2 (Task 3)
├── digest.py                  # Stage 3 (Task 4)
├── generate_html.py           # Stage 4 (Task 5)
├── templates/
│   ├── index.html.jinja       # page skeleton (Task 6)
│   ├── style.css              # design tokens + layout (Task 6)
│   └── app.js                 # client-side filter/search (Task 6)
├── tests/
│   ├── test_storage.py
│   ├── test_fetch_saved.py
│   ├── test_categorize.py
│   ├── test_digest.py
│   └── test_generate_html.py
├── data/                      # gitignored at runtime; posts.json, runs.json, summary.json, media/
├── dist/                      # gitignored at runtime; generated index.html
├── requirements.txt           # (Task 7)
├── .env.example                # (Task 7)
├── .gitignore                  # (Task 1)
└── README.md                   # (Task 7)
```

---

### Task 1: Repo scaffold + shared storage module

**Files:**
- Create: `config.py`
- Create: `storage.py`
- Create: `.gitignore`
- Test: `tests/test_storage.py`

**Interfaces:**
- Produces: `config.DATA_DIR`, `config.MEDIA_DIR`, `config.POSTS_FILE`, `config.RUNS_FILE`, `config.SUMMARY_FILE`, `config.SESSION_FILE`, `config.DIST_DIR`, `config.TEMPLATES_DIR`, `config.GROQ_MODEL: str`, `config.GROQ_API_KEY_ENV: str`, `config.IG_USERNAME_ENV: str`, `config.IG_PASSWORD_ENV: str`, `config.FALLBACK_TAG: str`
- Produces: `storage.load_json(path, default) -> Any`, `storage.save_json(path, data) -> None`

- [ ] **Step 1: Initialize git repo and `.gitignore`**

```bash
git init
```

Write `.gitignore`:

```gitignore
data/
dist/
ig_session.json
.env
__pycache__/
*.pyc
.pytest_cache/
```

- [ ] **Step 2: Write the failing tests for `storage.py`**

```python
# tests/test_storage.py
from storage import load_json, save_json


def test_load_json_returns_default_when_file_missing(tmp_path):
    missing = tmp_path / "missing.json"
    assert load_json(missing, default={}) == {}


def test_save_then_load_roundtrip(tmp_path):
    target = tmp_path / "sub" / "data.json"
    save_json(target, {"a": 1})
    assert load_json(target, default=None) == {"a": 1}


def test_save_json_is_atomic_no_leftover_tmp_file(tmp_path):
    target = tmp_path / "data.json"
    save_json(target, {"a": 1})
    tmp_file = target.with_suffix(target.suffix + ".tmp")
    assert not tmp_file.exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_storage.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'storage'`

- [ ] **Step 3: Write `config.py`**

```python
# config.py
import pathlib

BASE_DIR = pathlib.Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = DATA_DIR / "media"
POSTS_FILE = DATA_DIR / "posts.json"
RUNS_FILE = DATA_DIR / "runs.json"
SUMMARY_FILE = DATA_DIR / "summary.json"
SESSION_FILE = BASE_DIR / "ig_session.json"
DIST_DIR = BASE_DIR / "dist"
TEMPLATES_DIR = BASE_DIR / "templates"

GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_KEY_ENV = "GROQ_API_KEY"
IG_USERNAME_ENV = "IG_USERNAME"
IG_PASSWORD_ENV = "IG_PASSWORD"

FALLBACK_TAG = "Other"
```

- [ ] **Step 4: Write `storage.py`**

```python
# storage.py
import json
import pathlib


def load_json(path, default):
    path = pathlib.Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    tmp_path.replace(path)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_storage.py -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add config.py storage.py .gitignore tests/test_storage.py
git commit -m "chore: scaffold config/storage modules"
```

---

### Task 2: `fetch_saved.py` — incremental fetch + dedupe

**Files:**
- Create: `fetch_saved.py`
- Test: `tests/test_fetch_saved.py`

**Interfaces:**
- Consumes: `config.MEDIA_DIR`, `config.POSTS_FILE`, `config.RUNS_FILE`, `config.SESSION_FILE`, `config.IG_USERNAME_ENV`, `config.IG_PASSWORD_ENV` (from Task 1); `storage.load_json`, `storage.save_json`
- Produces: `fetch_saved.build_post_record(media, run_timestamp) -> dict`, `fetch_saved.filter_new_media(media_list, existing_pks) -> list`, `fetch_saved.append_run(runs, timestamp, new_count) -> list`, `fetch_saved.download_thumbnail(url, dest_path) -> str`, `fetch_saved.get_client() -> instagrapi.Client`, `fetch_saved.main() -> None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_fetch_saved.py
import datetime
from unittest.mock import patch, Mock

from fetch_saved import build_post_record, filter_new_media, append_run, download_thumbnail


class FakeUser:
    def __init__(self, username):
        self.username = username


class FakeMedia:
    def __init__(self, pk, code, caption_text, username, media_type=1,
                 taken_at=None, thumbnail_url="https://example.com/thumb.jpg"):
        self.pk = pk
        self.code = code
        self.caption_text = caption_text
        self.user = FakeUser(username)
        self.media_type = media_type
        self.taken_at = taken_at or datetime.datetime(2026, 6, 30, 10, 15, 0)
        self.thumbnail_url = thumbnail_url
        self.resources = []


def test_build_post_record_shapes_all_fields():
    media = FakeMedia(pk=123, code="Cx1AbCdEfGh", caption_text="hello world", username="example_account")
    record = build_post_record(media, run_timestamp="2026-07-06T08:00:00")

    assert record["pk"] == "123"
    assert record["platform"] == "instagram"
    assert record["code"] == "Cx1AbCdEfGh"
    assert record["url"] == "https://www.instagram.com/p/Cx1AbCdEfGh/"
    assert record["username"] == "example_account"
    assert record["profile_url"] == "https://www.instagram.com/example_account/"
    assert record["caption"] == "hello world"
    assert record["taken_at"] == "2026-06-30 10:15:00"
    assert record["thumbnail"] == "data/media/123.jpg"
    assert record["tags"] == []
    assert record["summary"] == ""
    assert record["ingested_run"] == "2026-07-06T08:00:00"


def test_build_post_record_handles_missing_caption():
    media = FakeMedia(pk=456, code="Abc", caption_text=None, username="someone")
    record = build_post_record(media, run_timestamp="2026-07-06T08:00:00")
    assert record["caption"] == ""


def test_filter_new_media_excludes_existing_pks():
    media_list = [FakeMedia(pk=1, code="a", caption_text="", username="u"),
                  FakeMedia(pk=2, code="b", caption_text="", username="u")]
    result = filter_new_media(media_list, existing_pks={"1"})
    assert [m.pk for m in result] == [2]


def test_append_run_adds_entry():
    runs = [{"timestamp": "2026-06-29T08:00:00", "new_count": 41}]
    result = append_run(runs, "2026-07-06T08:00:00", 6)
    assert result[-1] == {"timestamp": "2026-07-06T08:00:00", "new_count": 6}
    assert len(result) == 2


def test_download_thumbnail_skips_existing_file(tmp_path):
    dest = tmp_path / "123.jpg"
    dest.write_bytes(b"already here")
    with patch("fetch_saved.requests.get") as mock_get:
        result = download_thumbnail("https://example.com/x.jpg", dest)
    mock_get.assert_not_called()
    assert result == str(dest)


def test_download_thumbnail_writes_response_bytes(tmp_path):
    dest = tmp_path / "sub" / "123.jpg"
    fake_response = Mock(content=b"imgbytes")
    fake_response.raise_for_status = Mock()
    with patch("fetch_saved.requests.get", return_value=fake_response) as mock_get:
        result = download_thumbnail("https://example.com/x.jpg", dest)
    mock_get.assert_called_once_with("https://example.com/x.jpg", timeout=30)
    assert dest.read_bytes() == b"imgbytes"
    assert result == str(dest)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_fetch_saved.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'fetch_saved'`

- [ ] **Step 3: Write `fetch_saved.py`**

```python
# fetch_saved.py
import datetime
import os
import pathlib

import requests

import config
from storage import load_json, save_json


def build_post_record(media, run_timestamp):
    pk = str(media.pk)
    username = media.user.username
    return {
        "pk": pk,
        "platform": "instagram",
        "code": media.code,
        "url": f"https://www.instagram.com/p/{media.code}/",
        "username": username,
        "profile_url": f"https://www.instagram.com/{username}/",
        "caption": media.caption_text or "",
        "media_type": media.media_type,
        "taken_at": media.taken_at.strftime("%Y-%m-%d %H:%M:%S"),
        "thumbnail": f"data/media/{pk}.jpg",
        "tags": [],
        "summary": "",
        "ingested_run": run_timestamp,
    }


def filter_new_media(media_list, existing_pks):
    return [m for m in media_list if str(m.pk) not in existing_pks]


def append_run(runs, timestamp, new_count):
    runs.append({"timestamp": timestamp, "new_count": new_count})
    return runs


def download_thumbnail(url, dest_path):
    dest_path = pathlib.Path(dest_path)
    if dest_path.exists():
        return str(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    dest_path.write_bytes(response.content)
    return str(dest_path)


def get_client():
    from instagrapi import Client

    cl = Client()
    if config.SESSION_FILE.exists():
        cl.load_settings(config.SESSION_FILE)
        try:
            cl.get_timeline_feed()
            return cl
        except Exception:
            pass
    username = os.environ[config.IG_USERNAME_ENV]
    password = os.environ[config.IG_PASSWORD_ENV]
    cl.login(username, password)
    cl.dump_settings(config.SESSION_FILE)
    return cl


def media_thumbnail_url(media):
    if getattr(media, "thumbnail_url", None):
        return str(media.thumbnail_url)
    if getattr(media, "resources", None):
        return str(media.resources[0].thumbnail_url)
    return None


def main():
    run_timestamp = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    posts = load_json(config.POSTS_FILE, default={})
    runs = load_json(config.RUNS_FILE, default=[])

    cl = get_client()
    saved = cl.saved_medias()
    new_media = filter_new_media(saved, existing_pks=set(posts.keys()))

    for media in new_media:
        record = build_post_record(media, run_timestamp)
        thumb_url = media_thumbnail_url(media)
        if thumb_url:
            try:
                download_thumbnail(thumb_url, config.MEDIA_DIR / f"{record['pk']}.jpg")
            except Exception as exc:
                print(f"warning: thumbnail download failed for {record['pk']}: {exc}")
        posts[record["pk"]] = record

    if new_media:
        runs = append_run(runs, run_timestamp, len(new_media))

    save_json(config.POSTS_FILE, posts)
    save_json(config.RUNS_FILE, runs)
    print(f"fetch_saved: {len(new_media)} new post(s) ingested (total {len(posts)})")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_fetch_saved.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add fetch_saved.py tests/test_fetch_saved.py
git commit -m "feat: add fetch_saved.py with incremental dedupe"
```

---

### Task 3: `categorize.py` — tagging + summarization

**Files:**
- Create: `categorize.py`
- Test: `tests/test_categorize.py`

**Interfaces:**
- Consumes: `config.GROQ_MODEL`, `config.GROQ_API_KEY_ENV`, `config.FALLBACK_TAG`, `config.POSTS_FILE`; `storage.load_json`, `storage.save_json`
- Produces: `categorize.build_prompt(caption, tag_pool) -> str`, `categorize.parse_response(raw_text) -> tuple[list[str], str]`, `categorize.fallback_result(caption) -> tuple[list[str], str]`, `categorize.categorize_post(groq_client, caption, tag_pool) -> tuple[list[str], str]`, `categorize.main() -> None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_categorize.py
import json
from unittest.mock import Mock

from categorize import build_prompt, parse_response, fallback_result, categorize_post


def test_build_prompt_lists_known_tags_sorted():
    prompt = build_prompt("a caption", {"Tech", "Recipes"})
    assert "Recipes, Tech" in prompt
    assert "a caption" in prompt


def test_build_prompt_handles_empty_tag_pool():
    prompt = build_prompt("a caption", set())
    assert "(none yet)" in prompt


def test_parse_response_extracts_tags_and_summary():
    raw = json.dumps({"tags": ["Recipes", "Weeknight"], "summary": "A quick recipe."})
    tags, summary = parse_response(raw)
    assert tags == ["Recipes", "Weeknight"]
    assert summary == "A quick recipe."


def test_parse_response_allows_empty_tags():
    raw = json.dumps({"tags": [], "summary": "Untagged post."})
    tags, summary = parse_response(raw)
    assert tags == []
    assert summary == "Untagged post."


def test_parse_response_rejects_non_list_tags():
    raw = json.dumps({"tags": "Recipes", "summary": "x"})
    try:
        parse_response(raw)
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_fallback_result_truncates_caption():
    caption = "x" * 200
    tags, summary = fallback_result(caption)
    assert tags == ["Other"]
    assert len(summary) <= 120


def test_fallback_result_handles_empty_caption():
    tags, summary = fallback_result("")
    assert tags == ["Other"]
    assert summary == "(no caption)"


def test_categorize_post_returns_parsed_result_on_success():
    fake_message = Mock(content=json.dumps({"tags": ["Tech"], "summary": "Neat gadget."}))
    fake_choice = Mock(message=fake_message)
    fake_response = Mock(choices=[fake_choice])
    fake_client = Mock()
    fake_client.chat.completions.create.return_value = fake_response

    tags, summary = categorize_post(fake_client, "some caption", {"Tech"})
    assert tags == ["Tech"]
    assert summary == "Neat gadget."


def test_categorize_post_falls_back_on_exception():
    fake_client = Mock()
    fake_client.chat.completions.create.side_effect = RuntimeError("rate limited")

    tags, summary = categorize_post(fake_client, "a caption about food", {"Tech"})
    assert tags == ["Other"]
    assert summary
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_categorize.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'categorize'`

- [ ] **Step 3: Write `categorize.py`**

```python
# categorize.py
import json
import os

import config
from storage import load_json, save_json


def build_prompt(caption, tag_pool):
    tag_list = ", ".join(sorted(tag_pool)) if tag_pool else "(none yet)"
    return (
        "You are tagging a saved Instagram post for a personal archive.\n"
        f"Known tags so far: {tag_list}\n"
        "Reuse a known tag whenever it fits. Only propose a new tag if nothing "
        "existing fits well. Return strict JSON with this exact shape:\n"
        '{"tags": ["Tag1", "Tag2"], "summary": "one line summary"}\n'
        "tags may be an empty list if nothing fits. summary must be a single sentence.\n\n"
        f"Caption:\n{caption[:1500]}"
    )


def parse_response(raw_text):
    data = json.loads(raw_text)
    tags = data.get("tags", [])
    if not isinstance(tags, list):
        raise ValueError("tags must be a list")
    summary = data.get("summary", "")
    return [str(t).strip() for t in tags if str(t).strip()], str(summary).strip()


def fallback_result(caption):
    trimmed = caption.strip().replace("\n", " ")[:120]
    return [config.FALLBACK_TAG], trimmed or "(no caption)"


def categorize_post(groq_client, caption, tag_pool):
    prompt = build_prompt(caption, tag_pool)
    try:
        response = groq_client.chat.completions.create(
            model=config.GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        raw_text = response.choices[0].message.content
        return parse_response(raw_text)
    except Exception as exc:
        print(f"warning: categorize failed, falling back to 'Other': {exc}")
        return fallback_result(caption)


def main():
    posts = load_json(config.POSTS_FILE, default={})
    pending = {pk: p for pk, p in posts.items() if not p.get("summary")}
    if not pending:
        print("categorize: nothing to do")
        return

    from groq import Groq

    groq_client = Groq(api_key=os.environ[config.GROQ_API_KEY_ENV])

    tag_pool = set()
    for p in posts.values():
        tag_pool.update(p.get("tags", []))

    for post in pending.values():
        tags, summary = categorize_post(groq_client, post.get("caption", ""), tag_pool)
        post["tags"] = tags
        post["summary"] = summary
        tag_pool.update(tags)

    save_json(config.POSTS_FILE, posts)
    print(f"categorize: processed {len(pending)} post(s)")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_categorize.py -v`
Expected: PASS (9 passed)

- [ ] **Step 5: Commit**

```bash
git add categorize.py tests/test_categorize.py
git commit -m "feat: add categorize.py with Groq tagging and graceful fallback"
```

---

### Task 4: `digest.py` — all-time + since-last-run digests

**Files:**
- Create: `digest.py`
- Test: `tests/test_digest.py`

**Interfaces:**
- Consumes: `config.GROQ_MODEL`, `config.GROQ_API_KEY_ENV`, `config.POSTS_FILE`, `config.RUNS_FILE`, `config.SUMMARY_FILE`; `storage.load_json`, `storage.save_json`
- Produces: `digest.compute_tag_frequency(posts) -> dict`, `digest.compute_top_accounts(posts, limit=10) -> dict`, `digest.posts_for_run(posts, run_timestamp) -> list`, `digest.build_narrative_prompt(stats) -> str`, `digest.generate_narrative(groq_client, stats) -> str`, `digest.build_all_time(groq_client, posts) -> dict`, `digest.build_since_last_run(groq_client, posts, runs) -> dict | None`, `digest.main() -> None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_digest.py
from unittest.mock import Mock

from digest import (
    compute_tag_frequency,
    compute_top_accounts,
    posts_for_run,
    build_narrative_prompt,
    generate_narrative,
    build_since_last_run,
)

SAMPLE_POSTS = {
    "1": {"pk": "1", "username": "chef_a", "tags": ["Recipes"], "ingested_run": "2026-07-06T08:00:00"},
    "2": {"pk": "2", "username": "chef_a", "tags": ["Recipes", "Weeknight"], "ingested_run": "2026-06-29T08:00:00"},
    "3": {"pk": "3", "username": "dev_b", "tags": ["Tech"], "ingested_run": "2026-07-06T08:00:00"},
}


def test_compute_tag_frequency_counts_across_posts():
    freq = compute_tag_frequency(SAMPLE_POSTS)
    assert freq["Recipes"] == 2
    assert freq["Weeknight"] == 1
    assert freq["Tech"] == 1


def test_compute_top_accounts_counts_and_limits():
    top = compute_top_accounts(SAMPLE_POSTS, limit=1)
    assert top == {"chef_a": 2}


def test_posts_for_run_filters_by_timestamp():
    scoped = posts_for_run(SAMPLE_POSTS, "2026-07-06T08:00:00")
    assert {p["pk"] for p in scoped} == {"1", "3"}


def test_build_narrative_prompt_includes_stats():
    prompt = build_narrative_prompt({"total_posts": 3, "tag_frequency": {"Recipes": 2, "Tech": 1}})
    assert "3" in prompt
    assert "Recipes" in prompt


def test_generate_narrative_returns_model_text_on_success():
    fake_message = Mock(content="Your archive leans toward recipes.")
    fake_choice = Mock(message=fake_message)
    fake_client = Mock()
    fake_client.chat.completions.create.return_value = Mock(choices=[fake_choice])

    text = generate_narrative(fake_client, {"total_posts": 3, "tag_frequency": {}})
    assert text == "Your archive leans toward recipes."


def test_generate_narrative_falls_back_on_exception():
    fake_client = Mock()
    fake_client.chat.completions.create.side_effect = RuntimeError("down")

    text = generate_narrative(fake_client, {"total_posts": 3, "tag_frequency": {}})
    assert "unavailable" in text.lower()


def test_build_since_last_run_none_when_no_runs():
    fake_client = Mock()
    assert build_since_last_run(fake_client, SAMPLE_POSTS, runs=[]) is None


def test_build_since_last_run_none_when_zero_new_count():
    fake_client = Mock()
    runs = [{"timestamp": "2026-07-06T08:00:00", "new_count": 0}]
    assert build_since_last_run(fake_client, SAMPLE_POSTS, runs) is None


def test_build_since_last_run_builds_scoped_summary():
    fake_message = Mock(content="Two new posts this week.")
    fake_choice = Mock(message=fake_message)
    fake_client = Mock()
    fake_client.chat.completions.create.return_value = Mock(choices=[fake_choice])
    runs = [{"timestamp": "2026-07-06T08:00:00", "new_count": 2}]

    result = build_since_last_run(fake_client, SAMPLE_POSTS, runs)
    assert result["run_timestamp"] == "2026-07-06T08:00:00"
    assert result["new_count"] == 2
    assert result["narrative"] == "Two new posts this week."
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_digest.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'digest'`

- [ ] **Step 3: Write `digest.py`**

```python
# digest.py
import os
from collections import Counter

import config
from storage import load_json, save_json


def compute_tag_frequency(posts):
    counter = Counter()
    for p in posts.values():
        counter.update(p.get("tags", []))
    return dict(counter.most_common())


def compute_top_accounts(posts, limit=10):
    counter = Counter(p["username"] for p in posts.values())
    return dict(counter.most_common(limit))


def posts_for_run(posts, run_timestamp):
    return [p for p in posts.values() if p.get("ingested_run") == run_timestamp]


def build_narrative_prompt(stats):
    tag_freq = stats.get("tag_frequency", {})
    top_tags = ", ".join(f"{tag} ({count})" for tag, count in list(tag_freq.items())[:8])
    return (
        "Write one short, warm paragraph (2-3 sentences) characterizing this personal "
        "Instagram saved-posts archive. Speak directly to the owner as 'you/your'.\n"
        f"Total posts: {stats.get('total_posts', 0)}\n"
        f"Top tags: {top_tags or '(none yet)'}\n"
        "Do not invent facts beyond what's given."
    )


def generate_narrative(groq_client, stats):
    prompt = build_narrative_prompt(stats)
    try:
        response = groq_client.chat.completions.create(
            model=config.GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content.strip()
    except Exception as exc:
        print(f"warning: narrative generation failed: {exc}")
        return "Narrative unavailable this run — check the stats below instead."


def build_all_time(groq_client, posts):
    stats = {
        "total_posts": len(posts),
        "tag_frequency": compute_tag_frequency(posts),
        "top_accounts": compute_top_accounts(posts),
    }
    stats["narrative"] = generate_narrative(groq_client, stats)
    return stats


def build_since_last_run(groq_client, posts, runs):
    if not runs:
        return None
    last_run = runs[-1]
    if last_run.get("new_count", 0) <= 0:
        return None
    scoped = posts_for_run(posts, last_run["timestamp"])
    if not scoped:
        return None
    stats = {
        "total_posts": len(scoped),
        "tag_frequency": compute_tag_frequency({p["pk"]: p for p in scoped}),
    }
    narrative = generate_narrative(groq_client, stats)
    return {
        "run_timestamp": last_run["timestamp"],
        "new_count": last_run["new_count"],
        "narrative": narrative,
    }


def main():
    posts = load_json(config.POSTS_FILE, default={})
    runs = load_json(config.RUNS_FILE, default=[])

    from groq import Groq

    groq_client = Groq(api_key=os.environ[config.GROQ_API_KEY_ENV])

    summary = {"all_time": build_all_time(groq_client, posts)}
    since_last_run = build_since_last_run(groq_client, posts, runs)
    if since_last_run:
        summary["since_last_run"] = since_last_run

    save_json(config.SUMMARY_FILE, summary)
    print("digest: summary.json written")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_digest.py -v`
Expected: PASS (9 passed)

- [ ] **Step 5: Commit**

```bash
git add digest.py tests/test_digest.py
git commit -m "feat: add digest.py for all-time and since-last-run summaries"
```

---

### Task 5: `generate_html.py` — static page build

**Files:**
- Create: `generate_html.py`
- Test: `tests/test_generate_html.py`
- Note: depends on `templates/index.html.jinja`, `templates/style.css`, `templates/app.js` from Task 6. Write this task's test with minimal placeholder template files created inline by the test itself (via `tmp_path` + monkeypatch on `config.TEMPLATES_DIR`) so Task 5 and Task 6 aren't order-locked.

**Interfaces:**
- Consumes: `config.POSTS_FILE`, `config.SUMMARY_FILE`, `config.DIST_DIR`, `config.TEMPLATES_DIR`; `storage.load_json`
- Produces: `generate_html.build_page_data(posts, summary) -> dict`, `generate_html.render_html(posts, summary) -> str`, `generate_html.main() -> None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_generate_html.py
import config
from generate_html import build_page_data, render_html

SAMPLE_POSTS = {
    "2": {
        "pk": "2", "platform": "instagram", "code": "B", "url": "https://www.instagram.com/p/B/",
        "username": "chef_a", "profile_url": "https://www.instagram.com/chef_a/",
        "caption": "second", "media_type": 1, "taken_at": "2026-07-05 09:00:00",
        "thumbnail": "data/media/2.jpg", "tags": ["Recipes"], "summary": "Second post.",
        "ingested_run": "2026-07-06T08:00:00",
    },
    "1": {
        "pk": "1", "platform": "instagram", "code": "A", "url": "https://www.instagram.com/p/A/",
        "username": "dev_b", "profile_url": "https://www.instagram.com/dev_b/",
        "caption": "first", "media_type": 1, "taken_at": "2026-06-30 10:00:00",
        "thumbnail": "data/media/1.jpg", "tags": [], "summary": "First post.",
        "ingested_run": "2026-06-29T08:00:00",
    },
}

SAMPLE_SUMMARY = {
    "all_time": {"total_posts": 2, "tag_frequency": {"Recipes": 1}, "narrative": "You save a lot of recipes."},
    "since_last_run": {"run_timestamp": "2026-07-06T08:00:00", "new_count": 1, "narrative": "One new recipe."},
}


def _write_minimal_templates(tmp_path, monkeypatch):
    templates_dir = tmp_path / "templates"
    templates_dir.mkdir()
    (templates_dir / "style.css").write_text("body { color: red; }", encoding="utf-8")
    (templates_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (templates_dir / "index.html.jinja").write_text(
        "<html><style>{{ style_css }}</style>"
        "<body>{{ total_posts }}"
        "{% if since_last_run %}<div class='since'>{{ since_last_run.narrative }}</div>{% endif %}"
        "<script id='archive-data' type='application/json'>{{ data_json }}</script>"
        "<script>{{ app_js }}</script></body></html>",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "TEMPLATES_DIR", templates_dir)


def test_build_page_data_sorts_newest_first_and_collects_tags():
    page_data = build_page_data(SAMPLE_POSTS, SAMPLE_SUMMARY)
    assert [p["pk"] for p in page_data["posts"]] == ["2", "1"]
    assert page_data["all_tags"] == ["Recipes"]


def test_render_html_inlines_data_and_since_last_run(tmp_path, monkeypatch):
    _write_minimal_templates(tmp_path, monkeypatch)
    html = render_html(SAMPLE_POSTS, SAMPLE_SUMMARY)
    assert "One new recipe." in html
    assert '"pk": "2"' in html or '"pk":"2"' in html
    assert "console.log('ok');" in html


def test_render_html_omits_since_last_run_when_absent(tmp_path, monkeypatch):
    _write_minimal_templates(tmp_path, monkeypatch)
    summary_without_since = {"all_time": SAMPLE_SUMMARY["all_time"]}
    html = render_html(SAMPLE_POSTS, summary_without_since)
    assert "class='since'" not in html
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_generate_html.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'generate_html'`

- [ ] **Step 3: Write `generate_html.py`**

```python
# generate_html.py
import json

import config
from storage import load_json


def load_template(name):
    return (config.TEMPLATES_DIR / name).read_text(encoding="utf-8")


def build_page_data(posts, summary):
    ordered = sorted(posts.values(), key=lambda p: p.get("taken_at", ""), reverse=True)
    all_tags = sorted({tag for p in ordered for tag in p.get("tags", [])})
    return {
        "posts": ordered,
        "all_tags": all_tags,
        "summary": summary,
    }


def render_html(posts, summary):
    from jinja2 import Template

    page_data = build_page_data(posts, summary)
    template = Template(load_template("index.html.jinja"))
    return template.render(
        style_css=load_template("style.css"),
        app_js=load_template("app.js"),
        data_json=json.dumps(page_data, ensure_ascii=False, indent=2),
        total_posts=len(posts),
        all_time_narrative=summary.get("all_time", {}).get("narrative", ""),
        since_last_run=summary.get("since_last_run"),
    )


def main():
    posts = load_json(config.POSTS_FILE, default={})
    summary = load_json(config.SUMMARY_FILE, default={"all_time": {}})
    html = render_html(posts, summary)
    config.DIST_DIR.mkdir(parents=True, exist_ok=True)
    out_path = config.DIST_DIR / "index.html"
    out_path.write_text(html, encoding="utf-8")
    print(f"generate_html: wrote {out_path}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_generate_html.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add generate_html.py tests/test_generate_html.py
git commit -m "feat: add generate_html.py static page builder"
```

---

### Task 6: Design templates — "The Scroll Archive"

**Files:**
- Create: `templates/style.css`
- Create: `templates/app.js`
- Create: `templates/index.html.jinja`

**Interfaces:**
- Consumes: template variables from Task 5's `render_html`: `style_css`, `app_js`, `data_json`, `total_posts`, `all_time_narrative`, `since_last_run` (dict with `run_timestamp`, `new_count`, `narrative`, or `None`)
- Consumes: `data_json` shape from Task 5's `build_page_data`: `{"posts": [...], "all_tags": [...], "summary": {...}}`. Each post has fields exactly as in spec §2.3 (`pk`, `platform`, `code`, `url`, `username`, `profile_url`, `caption`, `media_type`, `taken_at`, `thumbnail`, `tags`, `summary`, `ingested_run`).
- Produces: the rendered page's runtime contract — `#archive-data` script tag holding the JSON, `#card-grid` container, `#tag-filters` container, `#search-input`, `#empty-state` — consumed only by `app.js` itself (no other task reads these).

This task is implemented per the exact design spec in the technical plan (§3.2–§3.4: color tokens, JetBrains Mono/Inter typing, stamp-sticker tag motif, OR-logic tag filter, always-visible post/profile links, omit-when-empty since-last-run block, restrained hover-only motion). There is no automated test for visual output — verify manually per Step 4.

- [ ] **Step 1: Write `templates/style.css`**

```css
:root {
  --ink: #12141A;
  --surface: #1B1E26;
  --paper: #EFE7D6;
  --stamp-ink: #33384A;
  --amber: #D9A94E;
  --text-primary: #E9E6DD;
  --text-muted: #8A8D97;
}

* { box-sizing: border-box; }

body {
  margin: 0;
  background: var(--ink);
  color: var(--text-primary);
  font-family: 'Inter', system-ui, sans-serif;
  padding: 2.5rem 1.5rem 5rem;
}

.eyebrow {
  font-family: 'JetBrains Mono', monospace;
  letter-spacing: 0.18em;
  font-size: 0.8rem;
  color: var(--text-muted);
  margin: 0 0 0.75rem;
}

.stat {
  font-size: 1.1rem;
  color: var(--text-muted);
  margin: 0 0 1.25rem;
}

.stat-number {
  font-family: 'JetBrains Mono', monospace;
  font-size: 2.5rem;
  color: var(--text-primary);
  margin-right: 0.5rem;
}

.narrative {
  max-width: 640px;
  line-height: 1.6;
  color: var(--text-primary);
}

.since-block {
  max-width: 640px;
  border: 1px dashed var(--amber);
  border-radius: 6px;
  padding: 1rem 1.25rem;
  margin: 1.5rem 0 2.5rem;
}

.since-label {
  font-family: 'JetBrains Mono', monospace;
  color: var(--amber);
  font-size: 0.75rem;
  letter-spacing: 0.08em;
  margin: 0 0 0.5rem;
}

.controls {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: center;
  margin: 2rem 0;
}

.tag-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.chip {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.75rem;
  background: transparent;
  border: 1px solid var(--text-muted);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 0.35rem 0.85rem;
  cursor: pointer;
}

.chip-active {
  border-color: var(--amber);
  color: var(--amber);
}

.search {
  font-family: 'Inter', sans-serif;
  background: var(--surface);
  border: 1px solid var(--text-muted);
  color: var(--text-primary);
  border-radius: 6px;
  padding: 0.5rem 0.85rem;
  min-width: 220px;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 1.5rem;
}

.card {
  position: relative;
  background: var(--surface);
  border-radius: 10px;
  overflow: hidden;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.card:hover {
  transform: translateY(-3px);
  box-shadow: 0 12px 24px rgba(0, 0, 0, 0.35);
}

.card-thumb {
  position: relative;
  aspect-ratio: 1 / 1;
}

.card-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.stamp-stack {
  position: absolute;
  bottom: -0.6rem;
  right: -0.4rem;
  display: flex;
}

.stamp {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.65rem;
  background: var(--paper);
  color: var(--stamp-ink);
  padding: 0.25rem 0.5rem;
  border-radius: 2px;
  transform: rotate(-2deg);
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
  margin-left: -0.6rem;
}

.stamp:nth-child(2) { transform: rotate(3deg); }
.stamp:nth-child(3) { transform: rotate(-4deg); }

.card-body {
  padding: 1rem 1rem 1.1rem;
}

.card-meta {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.72rem;
  color: var(--text-muted);
  margin: 0 0 0.5rem;
}

.card-summary {
  font-size: 0.9rem;
  line-height: 1.45;
  margin: 0 0 0.85rem;
}

.card-links {
  display: flex;
  gap: 1rem;
  font-size: 0.78rem;
}

.card-links a {
  color: var(--amber);
  text-decoration: none;
}

.card-links a:hover {
  text-decoration: underline;
}

.empty-state {
  color: var(--text-muted);
  font-style: italic;
}
```

- [ ] **Step 2: Write `templates/app.js`**

```javascript
(function () {
  const raw = document.getElementById('archive-data').textContent;
  const data = JSON.parse(raw);
  const posts = data.posts;

  const grid = document.getElementById('card-grid');
  const emptyState = document.getElementById('empty-state');
  const filtersEl = document.getElementById('tag-filters');
  const searchInput = document.getElementById('search-input');

  const selectedTags = new Set();

  data.all_tags.forEach(function (tag) {
    const btn = document.createElement('button');
    btn.className = 'chip';
    btn.dataset.tag = tag;
    btn.textContent = tag;
    filtersEl.appendChild(btn);
  });

  function cardHtml(post) {
    const stamps = post.tags
      .map(function (tag) { return '<span class="stamp">' + tag + '</span>'; })
      .join('');
    const stampBlock = post.tags.length
      ? '<div class="stamp-stack">' + stamps + '</div>'
      : '';
    return (
      '<article class="card" data-pk="' + post.pk + '">' +
      '<div class="card-thumb"><img loading="lazy" src="' + post.thumbnail + '" alt="">' + stampBlock + '</div>' +
      '<div class="card-body">' +
      '<p class="card-meta">@' + post.username + ' &middot; ' + post.taken_at.slice(0, 10) + '</p>' +
      '<p class="card-summary">' + post.summary + '</p>' +
      '<p class="card-links">' +
      '<a href="' + post.url + '" target="_blank" rel="noopener">view post &#8599;</a>' +
      '<a href="' + post.profile_url + '" target="_blank" rel="noopener">@' + post.username + ' &#8599;</a>' +
      '</p></div></article>'
    );
  }

  function matchesSearch(post, term) {
    if (!term) return true;
    const haystack = (post.caption + ' ' + post.summary + ' ' + post.username).toLowerCase();
    return haystack.indexOf(term) !== -1;
  }

  function matchesTags(post) {
    if (selectedTags.size === 0) return true;
    return post.tags.some(function (tag) { return selectedTags.has(tag); });
  }

  function render() {
    const term = searchInput.value.trim().toLowerCase();
    const visible = posts.filter(function (post) {
      return matchesTags(post) && matchesSearch(post, term);
    });
    grid.innerHTML = visible.map(cardHtml).join('');
    emptyState.hidden = visible.length !== 0;
  }

  filtersEl.addEventListener('click', function (event) {
    const btn = event.target.closest('.chip');
    if (!btn) return;
    if (btn.dataset.tag === '__all__') {
      selectedTags.clear();
    } else if (selectedTags.has(btn.dataset.tag)) {
      selectedTags.delete(btn.dataset.tag);
    } else {
      selectedTags.add(btn.dataset.tag);
    }
    Array.from(filtersEl.children).forEach(function (chip) {
      const isAll = chip.dataset.tag === '__all__';
      const active = isAll ? selectedTags.size === 0 : selectedTags.has(chip.dataset.tag);
      chip.classList.toggle('chip-active', active);
    });
    render();
  });

  searchInput.addEventListener('input', render);

  render();
})();
```

- [ ] **Step 3: Write `templates/index.html.jinja`**

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Scroll Archive</title>
<style>{{ style_css }}</style>
</head>
<body>
  <header class="hero">
    <p class="eyebrow">THE SCROLL ARCHIVE</p>
    <p class="stat"><span class="stat-number">{{ "%03d"|format(total_posts) }}</span> posts rescued from the scroll</p>
    {% if all_time_narrative %}<p class="narrative">{{ all_time_narrative }}</p>{% endif %}
  </header>

  {% if since_last_run %}
  <section class="since-block">
    <p class="since-label">Since last check-in ({{ since_last_run.run_timestamp[:10] }})</p>
    <p class="narrative">{{ since_last_run.narrative }}</p>
  </section>
  {% endif %}

  <nav class="controls">
    <div class="tag-filters" id="tag-filters">
      <button class="chip chip-active" data-tag="__all__">All</button>
    </div>
    <input id="search-input" class="search" type="search" placeholder="search captions, summaries, accounts...">
  </nav>

  <main id="card-grid" class="card-grid"></main>
  <p id="empty-state" class="empty-state" hidden>Nothing tagged here yet.</p>

  <script id="archive-data" type="application/json">{{ data_json }}</script>
  <script>{{ app_js }}</script>
</body>
</html>
```

- [ ] **Step 4: Manual visual verification**

Run: `pytest tests/ -v` (confirm nothing broke), then run the real pipeline end to end once real data exists (Task 8), open `dist/index.html` directly in a browser (double-click, `file://` path) and confirm:
- Dark ink background, amber accents, no cream/terracotta default look.
- Tag stamps appear rotated, stacked, overlapping the thumbnail corner; zero-tag posts show no stamp.
- Clicking a tag chip filters to OR-matching posts; clicking "All" clears filters.
- Typing in search filters live across caption/summary/username.
- Every card shows both "view post ↗" and "@username ↗" links, and both open the right instagram.com URLs.
- Since-last-run block appears only when the latest run added posts.

- [ ] **Step 5: Commit**

```bash
git add templates/style.css templates/app.js templates/index.html.jinja
git commit -m "feat: implement Scroll Archive design (stamps, filters, dark theme)"
```

---

### Task 7: Dependencies, env template, README, cron docs

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `README.md`

**Interfaces:**
- Consumes: `config.IG_USERNAME_ENV`, `config.IG_PASSWORD_ENV`, `config.GROQ_API_KEY_ENV` (env var names from Task 1) for documentation accuracy.

- [ ] **Step 1: Write `requirements.txt`**

```
instagrapi>=2.1.0
groq>=0.11.0
jinja2>=3.1.0
python-dotenv>=1.0.0
requests>=2.31.0
pytest>=8.0.0
```

- [ ] **Step 2: Write `.env.example`**

```
IG_USERNAME=your_instagram_username
IG_PASSWORD=your_instagram_password
GROQ_API_KEY=your_groq_api_key
```

- [ ] **Step 3: Write `README.md`**

```markdown
# IG Saved Digest

Turns your Instagram "Saved" collection into a single self-contained, filterable
`dist/index.html` archive — tagged, summarized, and narrated by Groq's free-tier
Llama 3.3 70B, refreshed weekly (or on demand).

## Setup

1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill in:
   - `IG_USERNAME` / `IG_PASSWORD` — your Instagram login
   - `GROQ_API_KEY` — free key from https://console.groq.com
3. Load `.env` before running (either `python-dotenv`'s autoload in your shell
   profile, or `export $(cat .env | xargs)` on macOS/Linux, or set the three
   variables directly in your shell / Task Scheduler action).

## Running the pipeline

Run all four stages in order, each idempotent and safe to re-run:

```bash
python fetch_saved.py      # pulls new saved posts only, dedupes by pk
python categorize.py       # tags + summarizes posts missing a summary
python digest.py           # writes data/summary.json (all-time + since-last-run)
python generate_html.py    # rebuilds dist/index.html from current data/
```

Open `dist/index.html` directly in a browser — no server needed.

## Scheduling (weekly, Mondays 08:00)

**Linux/macOS (cron):**

```
0 8 * * 1 cd /path/to/ig-saved-digest && python fetch_saved.py && python categorize.py && python digest.py && python generate_html.py >> run.log 2>&1
```

**Windows (Task Scheduler):**

Create a weekly trigger (Monday, 08:00) with action:
`Program: python.exe`, `Arguments: fetch_saved.py && categorize.py && digest.py && generate_html.py`,
`Start in: C:\path\to\ig-saved-digest`. Set environment variables via a wrapper
`.bat` that loads `.env` first, since Task Scheduler doesn't read `.env` files itself.

**Known limitation:** Instagram may occasionally issue a login "challenge"
(email/SMS verification) that can't be resolved unattended — check `run.log`
after the scheduled run, especially the first few times.

## Testing

```bash
pytest -v
```

## Deferred work

See `ig-saved-digest-technical-plan.md` §6 for video/Reel transcription,
LinkedIn ingestion, and tag-vocabulary cleanup — none of these are built yet.
```

- [ ] **Step 4: Run full test suite**

Run: `pytest -v`
Expected: all tests from Tasks 1–5 pass (30 total).

- [ ] **Step 5: Commit**

```bash
git add requirements.txt .env.example README.md
git commit -m "docs: add setup, cron/Task Scheduler instructions, and README"
```

---

## Self-Review Notes

- **Spec coverage:** FR1 (Task 2 dedupe), FR2/FR3 (Task 3), FR4/FR5 (Task 4), FR6 (Task 6 card links), FR7 (Task 6 app.js filter/search), FR8 (every script has `main()` + CLI entry, cron doc in Task 7), FR9 (Task 3 uses caption only) — all covered. NFRs: session caching (Task 2 `get_client`), static output (Task 5/6), graceful degradation (Task 3 `fallback_result`) — all covered.
- **Placeholder scan:** no TBD/TODO markers; every step has runnable code.
- **Type consistency:** `build_post_record` → `pk: str`, `tags: list[str]`, `summary: str` used consistently through `categorize.py`, `digest.py`, `generate_html.py`. `runs` list-of-dicts shape (`timestamp`, `new_count`) matches across `fetch_saved.append_run` and `digest.build_since_last_run`.
