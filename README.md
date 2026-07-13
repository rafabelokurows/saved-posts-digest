# Instagram Saved Posts Digest

Turns Instagram's "Saved" collection into a browsable, tagged, searchable personal archive — plus a weekly email of what's new.

Full requirements/design rationale: [`ig-saved-digest-technical-plan.md`](ig-saved-digest-technical-plan.md).

## Pipeline

```
fetch_saved.py  ->  categorize.py  ->  digest.py  ->  generate_html.py  ->  notify.py
(instagrapi)        (Groq tags +       (Groq            (static page        (Gmail SMTP
 incremental          summaries)        narratives)      build)              digest email)
```

Each stage is idempotent and re-runnable on its own:
- `fetch_saved.py` only adds posts not already in `data/posts.json` (deduped by media `pk`).
- `categorize.py` only processes posts still missing a `summary`.
- `digest.py` recomputes stats/narratives from current state every time.
- `generate_html.py` always rebuilds `index.html` fresh from `data/`.
- `notify.py` reads the latest run's new posts and emails a digest; safe to re-run (just re-sends the same email).

Run the whole chain: `./run_digest.ps1` (or each script individually with `uv run python <script>.py`).

## Architecture decisions

**Why `instagrapi` instead of the official Graph API.** Instagram's official API doesn't expose saved posts at all — there's no supported way to read a personal account's saved collection. `instagrapi` (unofficial, reverse-engineered private API client) is the only practical free option. This is a deliberate ToS trade-off, mitigated by read-only usage and low, non-continuous polling (weekly).

**Why the "All posts" auto-collection, not `saved_medias()`.** The obvious-sounding `saved_medias()`-style call doesn't exist/return data on current Instagram; saved posts are exposed through the collections API instead, with an auto-generated "All posts" collection containing every save regardless of which custom collection (if any) it's filed under. `fetch_saved.py` fetches `cl.collections()` and picks the "All posts" one (name match, case-sensitive on the value Instagram currently returns) so custom collections don't need separate handling.

**Why session-cookie login instead of username/password.** Password login repeatedly hit Instagram's device-verification challenge flow, which can't be resolved unattended. Logging in with a captured `sessionid` (via `login_by_sessionid`) sidesteps that; the session is then cached to `ig_session.json` so subsequent runs don't need to re-authenticate at all.

**Why Groq instead of a paid LLM API.** Cost constraint from the outset: free tier first, paid only if there's no free option. Groq's free tier (Llama 3.3 70B, JSON mode) covers both tagging/summarization (`categorize.py`) and narrative generation (`digest.py`) at this archive's scale (~200 posts).

**Why a flat JSON file instead of a database.** Single-user, local-only, low volume (hundreds of posts, not millions). `data/posts.json` keyed by `pk` gives O(1) dedup lookups and is trivially inspectable/editable; a database would add operational weight (setup, migrations, backup) with no real benefit at this scale.

**Why the tag pool is allowed to grow organically.** `categorize.py` passes the current known-tag pool to the model and asks it to prefer reusing an existing tag, minting a new one only when nothing fits. This avoids both extremes: a fixed taxonomy (too rigid for an open-ended personal archive) and unconstrained free-form tagging (fragments into near-duplicates immediately). Periodic manual review of `data/summary.json`'s tag frequency is the intended cleanup mechanism — not automated, since merging near-duplicate tags is a judgment call.

**Why summarization degrades to "Other" + truncated caption on failure.** `categorize.py` catches per-post model failures (malformed JSON, empty response, etc.) and falls back rather than aborting the batch — one bad response shouldn't block categorizing the other 199 posts. Failed posts get tag `["Other"]` and are safe to leave as-is or re-run later once fixed upstream (they still have `summary` set, so they won't be retried automatically — this is a known limitation, not an oversight).

**Why the frontend is a single static HTML file with data inlined, not a client-server app.** No backend needed to browse the archive: `generate_html.py` inlines `data/posts.json` as a `<script>` JSON blob and does tag-filter/search entirely client-side. This matches the actual requirement (view it locally, no hosting) and avoids running a server for a personal, single-user tool.

**Why the digest email is `multipart/related` with inline (`cid:`) images instead of linking to hosted images.** Thumbnails only exist as local files (`data/media/*.jpg`) — there's no public URL to link to, and running an image host for a personal weekly email is disproportionate. Embedding each thumbnail as an inline MIME attachment referenced by `cid:` renders correctly in standard mail clients with zero external dependencies. New-post cards use `display:inline-block` (not CSS grid/flexbox) so the layout degrades gracefully across mail-client CSS support and wraps naturally regardless of how many posts (a handful or several dozen) shipped in a given run.

**Why Gmail SMTP + app password instead of a transactional email API (SendGrid, etc.).** Free-first constraint again, and volume is one email a week to one recipient — no case for a dedicated email service. `smtplib` is stdlib, no new dependency.

**Why the recipient is a hardcoded constant, not an env var.** This is explicitly a single-user personal tool (see technical plan, non-goals) with one fixed recipient. An env var would imply configurability that doesn't exist yet; adding one now would be speculative.

**Why scheduling is Windows Task Scheduler, not cron.** This runs on Windows; Task Scheduler is the native equivalent. `run_digest.ps1` chains all five stages; the "IG Saved Digest" scheduled task runs it weekly (Mondays 08:00).

## Setup

1. `uv sync` — installs dependencies from `pyproject.toml`/`uv.lock`.
2. Create `.env` (gitignored, never commit it) with:
   ```
   IG_USERNAME="..."
   IG_SESSIONID="..."          # captured Instagram session cookie
   GROQ_API_KEY="..."          # free tier at console.groq.com
   GMAIL_ADDRESS="you@gmail.com"
   GMAIL_APP_PASSWORD="..."    # 16-char app password, requires 2-Step Verification enabled
   ```
   To get a Gmail app password: enable 2-Step Verification at `myaccount.google.com/security`, then generate one at `myaccount.google.com/apppasswords`.
3. Run the pipeline once manually: `./run_digest.ps1`.
4. (Optional) Register the weekly scheduled task:
   ```powershell
   schtasks /create /tn "IG Saved Digest" /tr "powershell.exe -ExecutionPolicy Bypass -File <path>\run_digest.ps1" /sc weekly /d MON /st 08:00
   ```

## Known limitations

- Instagram may occasionally issue a login challenge (email/SMS verification) that can't be resolved unattended — worth an occasional manual check after a scheduled run.
- Posts that fail categorization once and get the `["Other"]` fallback aren't automatically retried (they already have a `summary`, which is the "needs processing" signal `categorize.py` checks).
- Video/Reel transcription and LinkedIn ingestion are deferred — see the technical plan's TODO section.

## Data (not committed)

`data/` (posts, runs, thumbnails), `.env`, and `ig_session.json` are all gitignored — they're either secrets or machine-generated state, not source.
