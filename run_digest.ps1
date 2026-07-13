Set-Location $PSScriptRoot
uv run python fetch_saved.py
uv run python categorize.py
uv run python digest.py
uv run python generate_html.py
uv run python notify.py
