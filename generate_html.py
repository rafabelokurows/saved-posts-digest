"""Build the static index.html archive page from data/posts.json + data/summary.json."""
import json
from pathlib import Path

DATA_DIR = Path("data")
POSTS_PATH = DATA_DIR / "posts.json"
SUMMARY_PATH = DATA_DIR / "summary.json"
OUTPUT_PATH = Path("index.html")

PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Scroll Archive</title>
<style>
{css}
</style>
</head>
<body>
<div class="wrap">
  <header class="masthead">
    <h1>THE SCROLL ARCHIVE</h1>
    <p class="stat"><span class="stat-num">{total_posts:03d}</span> posts rescued from the scroll</p>
  </header>

  {since_last_run_block}

  <div class="controls">
    <div class="chips" id="chips">
      <button class="chip active" data-tag="__all__">All</button>
      {tag_chips}
    </div>
    <input class="search" id="search" type="text" placeholder="search...">
  </div>

  <div class="grid" id="grid"></div>
  <p class="empty-state" id="empty-state" hidden>Nothing here yet.</p>
</div>

<script>
const POSTS = {posts_json};
</script>
<script>
{js}
</script>
</body>
</html>
"""

CSS = """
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
}
.wrap { max-width: 1600px; margin: 0 auto; padding: 48px 24px 80px; }
.masthead h1 {
  font-family: 'JetBrains Mono', monospace;
  font-size: 1.4rem;
  letter-spacing: 0.12em;
  color: var(--text-primary);
  margin: 0 0 8px;
}
.stat {
  font-family: 'JetBrains Mono', monospace;
  color: var(--text-muted);
  margin: 0 0 20px;
}
.stat-num { color: var(--amber); font-weight: 700; }
.narrative { max-width: 70ch; line-height: 1.6; color: var(--text-primary); }
.since-block {
  border: 1px solid var(--amber);
  border-radius: 6px;
  padding: 16px 20px;
  margin: 28px 0;
  background: rgba(217, 169, 78, 0.06);
}
.since-block h2 {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.85rem;
  letter-spacing: 0.08em;
  color: var(--amber);
  margin: 0 0 8px;
  text-transform: uppercase;
}
.since-block p { margin: 0; line-height: 1.6; }
.controls {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  margin: 32px 0 24px;
}
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.8rem;
  background: var(--surface);
  color: var(--text-muted);
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 6px 14px;
  cursor: pointer;
}
.chip.active { color: var(--ink); background: var(--amber); }
.search {
  font-family: 'Inter', sans-serif;
  background: var(--surface);
  border: 1px solid #2a2e3a;
  color: var(--text-primary);
  border-radius: 999px;
  padding: 8px 16px;
  min-width: 220px;
}
.search:focus { outline: 1px solid var(--amber); }
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(420px, 1fr));
  gap: 20px;
}
.card {
  display: flex;
  background: var(--surface);
  border-radius: 8px;
  overflow: visible;
  position: relative;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}
.card:hover { transform: translateY(-3px); box-shadow: 0 12px 24px rgba(0,0,0,0.35); }
.card-thumb-wrap { position: relative; flex: 0 0 120px; border-radius: 8px 0 0 8px; overflow: hidden; }
.card-thumb { width: 120px; height: 120px; object-fit: cover; display: block; }
.stamps { position: absolute; top: 6px; right: 6px; display: flex; flex-direction: column; gap: 4px; align-items: flex-end; }
.stamp {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.6rem;
  background: var(--paper);
  color: var(--stamp-ink);
  padding: 2px 6px;
  border-radius: 2px;
  transform: rotate(-2deg);
  box-shadow: 1px 2px 3px rgba(0,0,0,0.3);
  white-space: nowrap;
}
.stamp:nth-child(even) { transform: rotate(2deg); }
.card-body { flex: 1; min-width: 0; padding: 10px 14px 10px 16px; display: flex; flex-direction: column; justify-content: center; }
.card-meta {
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.72rem;
  color: var(--text-muted);
  margin: 0 0 6px;
}
.card-summary {
  margin: 0 0 10px;
  line-height: 1.4;
  font-size: 0.85rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.card-links { display: flex; gap: 14px; font-size: 0.8rem; }
.card-links a { color: var(--amber); text-decoration: none; }
.card-links a:hover { text-decoration: underline; }
.empty-state { text-align: center; color: var(--text-muted); margin-top: 60px; }
"""

JS = """
const grid = document.getElementById('grid');
const chipsEl = document.getElementById('chips');
const searchEl = document.getElementById('search');
const emptyState = document.getElementById('empty-state');

let activeTag = '__all__';
let query = '';

function render() {
  const q = query.trim().toLowerCase();
  const filtered = POSTS.filter(p => {
    const tagMatch = activeTag === '__all__' || (p.tags || []).includes(activeTag);
    if (!tagMatch) return false;
    if (!q) return true;
    const haystack = `${p.caption || ''} ${p.summary || ''} ${p.username || ''}`.toLowerCase();
    return haystack.includes(q);
  });

  grid.innerHTML = filtered.map(p => {
    const stamps = (p.tags || []).map(t => `<span class="stamp">${escapeHtml(t)}</span>`).join('');
    const date = p.taken_at ? p.taken_at.slice(0, 10) : '';
    return `
      <div class="card">
        <div class="card-thumb-wrap">
          <img class="card-thumb" src="${p.thumbnail || ''}" alt="" loading="lazy">
          <div class="stamps">${stamps}</div>
        </div>
        <div class="card-body">
          <p class="card-meta">@${escapeHtml(p.username)} &middot; ${date}</p>
          <p class="card-summary">${escapeHtml(p.summary || '')}</p>
          <div class="card-links">
            <a href="${p.url}" target="_blank" rel="noopener">view post &#8599;</a>
            <a href="${p.profile_url}" target="_blank" rel="noopener">@${escapeHtml(p.username)} &#8599;</a>
          </div>
        </div>
      </div>
    `;
  }).join('');

  emptyState.hidden = filtered.length !== 0;
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str || '';
  return div.innerHTML;
}

chipsEl.addEventListener('click', (e) => {
  const btn = e.target.closest('.chip');
  if (!btn) return;
  chipsEl.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  btn.classList.add('active');
  activeTag = btn.dataset.tag;
  render();
});

searchEl.addEventListener('input', (e) => {
  query = e.target.value;
  render();
});

render();
"""


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def build_since_block(summary):
    since = summary.get("since_last_run")
    if not since:
        return ""
    date = since["run_timestamp"][:10]
    return f"""
  <div class="since-block">
    <h2>Since last check-in ({date})</h2>
    <p>{since['narrative']}</p>
  </div>
  """


def main():
    posts = load_json(POSTS_PATH, {})
    summary = load_json(SUMMARY_PATH, {})

    if not posts:
        print("No posts found. Run fetch_saved.py first.")
        return

    all_time = summary.get("all_time", {})
    tag_frequency = all_time.get("tag_frequency", {})

    tag_chips = "\n      ".join(
        f'<button class="chip" data-tag="{tag}">{tag}</button>'
        for tag in tag_frequency.keys()
    )

    posts_list = sorted(posts.values(), key=lambda p: p.get("taken_at") or "", reverse=True)

    html = PAGE_TEMPLATE.format(
        css=CSS,
        js=JS,
        total_posts=all_time.get("total_posts", len(posts)),
        all_time_narrative=all_time.get("narrative", ""),
        since_last_run_block=build_since_block(summary),
        tag_chips=tag_chips,
        posts_json=json.dumps(posts_list, ensure_ascii=False),
    )

    OUTPUT_PATH.write_text(html, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} ({len(posts_list)} posts)")


if __name__ == "__main__":
    main()
