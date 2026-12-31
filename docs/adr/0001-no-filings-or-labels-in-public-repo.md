# No filings or labels in the public repo

The repo is public. We commit only a manifest of the filings (source URL + file hash) and a download script, never the filing files themselves. Gold labels stay out of the repo (in a private store or a gitignored folder) until the paper is released: once labels are on the public web, future LLMs can train on them, and the benchmark can no longer fairly test them. That can't be undone. API keys live in a gitignored `.env`.
