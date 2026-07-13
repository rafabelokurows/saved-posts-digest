# Instagram Saved Posts Digest — Technical Handoff Plan

**Project codename:** `ig-saved-digest`
**Owner:** Rafael
**Status:** Approved plan, pending implementation
**Last updated:** 2026-07-10

---

## 1. Business Requirements

### 1.1 Problem statement
Instagram's "Saved" collection becomes an unstructured, unsearchable dump over time. There's no native way to summarize it, tag it, or see what's actually been accumulated from daily browsing ("doom scrolling"). This project turns that raw collection into a personal, browsable, categorized archive.

### 1.2 Goals
- Automatically pull saved posts from Instagram on a recurring basis, without manual export.
- Summarize each post in one line and assign zero, one, or many descriptive tags.
- Provide an **all-time digest** (what the archive looks like as a whole) and a **since-last-run digest** (what changed since the previous check-in).
- Present everything in a single static, self-contained web page with a distinctive, intentional visual identity — not a generic dashboard template.
- Always preserve direct links back to the original post and to the poster's account, so anything interesting is one click away.

### 1.3 Non-goals (for this phase)
- Video/Reel transcription and ingestion (explicitly deferred — see [Section 6, TODO](#6-deferred-work--todo)).
- **LinkedIn saved-posts ingestion** — a real future want, but not built now (see [Section 6, TODO](#6-deferred-work--todo)). The data model below is shaped to accommodate it later without a rework.
- Multi-user support — this is a single-account personal tool.
- Cloud hosting/deployment — runs locally on the owner's machine.

### 1.4 Cost constraint (important, applies throughout)
**Use free methods first, wherever a free option exists — only reach for a paid API if there is no workable free alternative.** This governs every tool choice below:
- Instagram access → `instagrapi` (free, unofficial) rather than any paid scraping service.
- LLM summarization/tagging → **Groq's free tier** (Llama 3.3 70B) rather than a paid LLM API.
- Future video transcription → **local, offline `faster-whisper`** rather than a paid transcription API.
- Any future dependency should be evaluated free-option-first before considering a paid one.

### 1.5 Functional requirements
| # | Requirement |
|---|---|
| FR1 | Fetch saved posts automatically, incrementally (no duplicate re-processing). |
| FR2 | Each post gets 0–N tags, drawn from a reusable pool with the ability to mint new tags. |
| FR3 | Each post gets a one-line, human-readable summary. |
| FR4 | Generate an all-time narrative + statistical digest of the whole archive. |
| FR5 | Generate a "since last run" narrative + statistical digest, shown only when new posts exist. |
| FR6 | Every post card links to (a) the original post and (b) the poster's Instagram profile. |
| FR7 | Users can filter the archive by tag (multi-select, **OR** logic — matches any selected tag) and free-text search. |
| FR8 | Pipeline runs on a **weekly schedule** by default, but every step must also be runnable **on-demand**. |
| FR9 | Captions drive summarization/tagging for now; video/audio content is caption-only until transcription is added later. |

### 1.6 Non-functional requirements
- No paid infrastructure; runs on the owner's own machine.
- Session credentials cached locally so re-authentication isn't required every run.
- Static output (`index.html`) — no server process needed to view results.
- Resilient to partial failures (e.g., one post fails tagging → falls back to "Other" rather than crashing the batch).

---

## 2. System Architecture

### 2.1 Pipeline overview

```
 ┌────────────────┐     ┌────────────────┐     ┌────────────┐     ┌───────────────────┐
 │ fetch_saved.py │ --> │ categorize.py  │ --> │ digest.py  │ --> │ generate_html.py  │
 │ (instagrapi)   │     │ (Groq, tags +  │     │ (Groq,     │     │ (static page      │
 │ incremental    │     │ summaries)     │     │ narratives)│     │ build)             │
 └────────────────┘     └────────────────┘     └────────────┘     └───────────────────┘
        │                        │                    │                     │
        ▼                        ▼                    ▼                     ▼
  data/posts.json         data/posts.json      data/summary.json      index.html
  data/runs.json           (tags, summary          (all-time +
  data/media/*.jpg          fields filled)          since-last-run)
```

Each stage is idempotent and re-runnable: re-running `fetch_saved.py` only adds genuinely new posts; re-running `categorize.py` only processes posts still missing tags; `digest.py` recomputes from current state; `generate_html.py` always rebuilds the page fresh from `data/`.

**Design-for-extensibility note:** Rafael flagged a real (but not-yet-scheduled) interest in eventually including LinkedIn saved posts too. Rather than build multi-platform support now, the schema below adds a single `platform` field per post so `categorize.py`, `digest.py`, and `generate_html.py` are already platform-agnostic — a future `fetch_saved_linkedin.py` would just need to populate the same shape. See [Section 6](#6-deferred-work--todo) for the LinkedIn-specific feasibility notes.

### 2.2 File/module breakdown

**`fetch_saved.py`**
- Logs into Instagram via `instagrapi`; reuses a cached session (`ig_session.json`) when valid, falls back to interactive login (with 2FA/challenge handling) when not.
- Calls `saved_medias()`, skips anything already present in `data/posts.json` (deduped by post `pk`).
- Downloads a thumbnail per new post into `data/media/`.
- Records `url` (`instagram.com/p/{code}/`) and `profile_url` (`instagram.com/{username}/`) for every post — always present, never dropped downstream.
- Stamps every newly added post with the current run's timestamp (`ingested_run`), and appends `{timestamp, new_count}` to `data/runs.json`.

**`categorize.py`**
- For every post missing tags, sends the caption (first ~1500 chars) plus the current pool of known tags to Groq.
- Model returns a JSON object: a **list** of tags (can be empty) and a one-line summary.
- New tags proposed by the model are added to the reusable pool for subsequent posts in the same run (keeps the tag vocabulary from exploding while still allowing organic growth).
- Failures degrade gracefully: post gets tag `["Other"]` and a summary truncated from the raw caption, rather than blocking the batch.

**`digest.py`** *(new)*
- **All-time digest:** computes tag frequency, top saved accounts, total post count, then asks Groq for a short narrative paragraph characterizing the archive as a whole (e.g., recurring themes, dominant tags).
- **Since-last-run digest:** same treatment, scoped to posts whose `ingested_run` matches the most recent entry in `data/runs.json`. Omitted from the page entirely if the latest run added zero posts.
- Writes both to `data/summary.json`.

**`generate_html.py`**
- Reads `data/posts.json` + `data/summary.json`.
- Renders a single static `index.html` (see Section 3 for design) with all data inlined as JSON for client-side filtering — no backend needed to browse the archive.

### 2.3 Data model

**`data/posts.json`** — object keyed by post `pk`:
```json
{
  "pk": "3201234567890123456",
  "platform": "instagram",
  "code": "Cx1AbCdEfGh",
  "url": "https://www.instagram.com/p/Cx1AbCdEfGh/",
  "username": "example_account",
  "profile_url": "https://www.instagram.com/example_account/",
  "caption": "raw caption text...",
  "media_type": 1,
  "taken_at": "2026-06-30 10:15:00",
  "thumbnail": "data/media/3201234567890123456.jpg",
  "tags": ["Recipes", "Weeknight"],
  "summary": "A 20-minute one-pan chicken recipe for busy weeknights.",
  "ingested_run": "2026-07-06T08:00:00"
}
```
`platform` defaults to `"instagram"` for everything fetched today. It exists so a future `fetch_saved_linkedin.py` can write rows with `platform: "linkedin"` into the same file, and every downstream script (`categorize.py`, `digest.py`, `generate_html.py`) keeps working — including a natural "filter by platform" chip alongside the tag filters on the page whenever a second source exists. `pk` uniqueness would then need to be namespaced per platform (e.g., prefix with the platform name) to avoid ID collisions across sources.

**`data/runs.json`** — chronological run log:
```json
[
  {"timestamp": "2026-06-29T08:00:00", "new_count": 41},
  {"timestamp": "2026-07-06T08:00:00", "new_count": 6}
]
```

**`data/summary.json`**:
```json
{
  "all_time": {
    "total_posts": 47,
    "tag_frequency": {"Recipes": 14, "Tech": 9, "Humor": 8, "...": "..."},
    "top_accounts": {"example_account": 5, "...": "..."},
    "narrative": "Your archive leans heavily toward quick recipes and dev tools, with a steady undercurrent of meme accounts for balance..."
  },
  "since_last_run": {
    "run_timestamp": "2026-07-06T08:00:00",
    "new_count": 6,
    "narrative": "This week's haul was mostly design inspiration and two new finance accounts you hadn't saved from before."
  }
}
```

### 2.4 Scheduling
- **Default cadence:** weekly, via cron (or Task Scheduler on Windows). Example crontab entry (Mondays at 08:00):
  ```
  0 8 * * 1 cd /path/to/ig-saved-digest && python fetch_saved.py && python categorize.py && python digest.py && python generate_html.py >> run.log 2>&1
  ```
- **On-demand:** every script is a plain CLI entry point; the same four commands can be run manually anytime without waiting for the schedule.
- **Known limitation:** Instagram may occasionally issue a login "challenge" (email/SMS verification) that can't be resolved unattended — worth an occasional manual check of `run.log`, especially right after the scheduled run.

---

## 3. Frontend Design Plan

### 3.1 Concept
**"The Scroll Archive"** — treats each saved post as an indexed library card, literalizing the idea of rescuing something from an infinite, disposable scroll into a deliberate, browsable catalog. This is the frame that drives every visual decision below (via the `frontend-design` process: token system first, checked against generic defaults, then built).

### 3.2 Design tokens

**Color** (dark base — deliberately avoiding both the common cream+terracotta AI-default and the generic near-black+neon-accent default):
| Token | Hex | Usage |
|---|---|---|
| `ink` | `#12141A` | Page background |
| `surface` | `#1B1E26` | Card background |
| `paper` | `#EFE7D6` | Tag/stamp element only — never a background |
| `stamp-ink` | `#33384A` | Dark navy text on paper tags |
| `amber` | `#D9A94E` | Interactive accent — active filters, links, hover states |
| `text-primary` | `#E9E6DD` | Body text |
| `text-muted` | `#8A8D97` | Metadata, timestamps, secondary text |

**Type:**
- **JetBrains Mono** — hero stat, category stamps, metadata labels (typewritten catalog-label feel)
- **Inter** — captions, summaries, body copy (quiet, doesn't compete with the mono accents)

**Layout (wireframe):**
```
THE SCROLL ARCHIVE
047   posts rescued from the scroll
[all-time narrative paragraph]

┌─ Since last check-in (Jul 6) ──────────────┐
│ [since-last-run narrative paragraph]        │
└──────────────────────────────────────────────┘

[All] [Recipes] [Tech] [Humor] [Design] [+more]      [ search... ]

┌──────────┐  ┌──────────┐  ┌──────────┐
│ [thumb]  │  │ [thumb]  │  │ [thumb]  │
│      ↘TAG│  │      ↘TAG│  │      ↘TAG│   ← stamp overlaps thumbnail corner, rotated -2°
│ @user · date              │
│ one-line summary          │
│ view post ↗   @user ↗     │   ← both links always present
└──────────┘  └──────────┘  └──────────┘
```

**Signature element:** the tag(s) rendered as literal paper stamp stickers — rotated slightly, overlapping the thumbnail's corner, like a librarian's date-due stamp. A post with multiple tags shows a small stack of stamps, fanned slightly. A post with zero tags shows no stamp at all (deliberately — empty is a valid, quiet state, not an error).

**Motion:** restrained — a subtle card lift + shadow on hover, nothing more. No page-load animation flourishes; the stamp motif carries the personality, everything else stays disciplined.

### 3.3 Interaction behavior
- **Tag filter:** multi-select chips; **OR logic** — selecting multiple tags broadens results to any post matching at least one selected tag.
- **Search:** free-text, matches against caption, summary, and username.
- **Since-last-run block:** only rendered when the most recent run added at least one post; otherwise omitted entirely rather than shown empty.
- **Links:** every card always shows both the post link (`view post ↗`) and the account link (`@username ↗`) — never conditionally hidden.

### 3.4 Copy tone
Plain, active-voice, first-person-adjacent (the archive is "yours"). Empty/zero states are framed as invitations, not errors (e.g., a tag with no posts yet would read "Nothing tagged here yet" rather than a bare "0 results").

---

## 4. Tooling & Dependencies (free-first)

| Need | Free choice | Why |
|---|---|---|
| Instagram data access | `instagrapi` | Free, unofficial client; official Graph API doesn't expose saved posts at all |
| Tagging + summarization | Groq API (Llama 3.3 70B), free tier | Free, fast, supports JSON-mode responses |
| (Future) video transcription | `faster-whisper`, local | Runs offline, no API key, no per-call cost |
| HTML/CSS/JS | Hand-written static page | No framework/build step, no hosting cost |
| Scheduling | OS-native cron / Task Scheduler | Free, no third-party automation service needed |

No step in this pipeline currently requires a paid service. If a future requirement can't be met for free (e.g., higher-volume LLM calls exceeding Groq's free-tier limits), that should be flagged explicitly before defaulting to a paid option.

---

## 5. Risks & Considerations
- **ToS risk:** `instagrapi` is unofficial; automated login/scraping is against Instagram's Terms of Service. Risk is mitigated by read-only usage, low volume (<100 posts), and weekly (not constant) polling — but the risk isn't zero, and accounts can occasionally be challenged or rate-limited.
- **Session/2FA friction:** Instagram may require a manual challenge response periodically; fully unattended operation can't be 100% guaranteed.
- **Groq free-tier rate limits:** batch categorization should be paced if the archive grows well beyond the current ~100-post scale.
- **Tag vocabulary drift:** allowing the model to mint new tags indefinitely could fragment the tag pool over time; worth periodically reviewing `data/summary.json`'s tag frequency to spot near-duplicate tags.
- **LinkedIn is a harder scraping target than Instagram:** there's no equivalent to `instagrapi` with the same maturity/community size, and LinkedIn's anti-automation detection is generally stricter. A free/unofficial approach is likely still possible (e.g., browser automation against the logged-in "My items > Saved posts" page rather than a packaged API client), but it needs its own feasibility check before committing to it — flagged in Section 6 rather than assumed solved.

---

## 6. Deferred Work / TODO
- [ ] **Video/Reel transcription:** download clip via `instagrapi`, transcribe locally with `faster-whisper` (free, offline), feed transcript into `categorize.py` alongside/instead of caption.
- [ ] **LinkedIn saved-posts ingestion:** research a free/unofficial fetch method (likely browser automation against the logged-in saved-items page, since no mature `instagrapi`-equivalent exists for LinkedIn); write a `fetch_saved_linkedin.py` that emits rows in the same schema (`platform: "linkedin"`); add a platform filter chip to the page once a second source exists.
- [ ] Periodic tag vocabulary cleanup/merge pass.
- [ ] Optional: notification (email/desktop) when a scheduled run fails or hits a challenge.

---

## 7. Build Sequence (next step)
1. `fetch_saved.py`
2. `categorize.py`
3. `digest.py`
4. `generate_html.py`
5. `requirements.txt` + `README.md` (setup, cron example, manual-run instructions)
