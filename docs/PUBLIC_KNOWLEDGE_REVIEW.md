# Public knowledge intake and review

DomainBridge can retrieve short passages from public HTML/plain-text pages to complement its curated packs. When a learner asks a knowledge question, retrieved approved excerpts are passed to the existing Groq chat provider with instructions to answer only from those excerpts and cite source IDs. When retrieval finds nothing, the assistant explicitly declines to guess; when model synthesis is unavailable, it shows the excerpts directly. Citations improve traceability but do not prove a claim is correct. The system does **not** crawl the web automatically or automatically trust fetched pages. URL intake is an explicit operator action; fetched text remains pending until a human reviews and approves it. Only approved documents can appear in learner answers or discovery, with publisher/source type, fetch date, excerpt, and source URL shown.

## Intake and review

```bash
python -m tools.knowledge add https://example.org/guide \
  --title "Guide title" --publisher "Example Institute" --type research \
  --published-at 2026-10-01
# For a JavaScript-rendered public page, opt into a fresh headless Chromium session:
python -m tools.knowledge add https://example.org/public-post --render --type practitioner
python -m tools.knowledge list --status pending
python -m tools.knowledge show 1
python -m tools.knowledge review 1 approved \
  --note "Checked publication date, methodology, and key claims against two independent sources."
```

Supported source types: `official`, `research`, `practitioner`, `news`, `other`, `unspecified`. For practitioner material, preserve that label: it is lived/professional perspective, not automatically generalizable evidence. Reject or leave pending pages that are promotional, unverifiable, outdated for the claim, misleading, or outside the project's scope. Approval requires a non-empty review note; that note is an audit cue, not proof of correctness.

A good review checks the original page and author/publisher, date and context, conflicts of interest, evidence/methods, and whether important factual claims are corroborated by independent authoritative sources. Keep competing perspectives where the evidence is genuinely unsettled; do not present retrieved text as consensus or personalized professional advice. Re-fetching an existing URL returns it to pending review, so changed content is never silently retained as approved.

## Install the scraping tools

`requirements.txt` and `pyproject.toml` include BeautifulSoup and Playwright. After installing the Python requirements, install the Chromium browser binary once if you intend to use `--render`:

```bash
pip install -r requirements.txt
playwright install chromium
```

Static fetching does not need the browser binary. If Playwright's browser is not installed, the `--render` command reports a setup error rather than silently using another method.

## Safeguards and limitations

- Only HTTP(S) URLs are accepted. Local/private host targets, embedded URL credentials, non-HTML/text media, pages over 1 MB, and extracted text over 40,000 characters are rejected/truncated. Redirect targets are revalidated.
- Retrieval is simple lexical matching across approved documents, not semantic search, fact checking, or a misinformation detector. Ranking is approximate; learners see the source and date so they can inspect it.
- Intake is manual and operator-triggered. Static HTML/text is preferred and parsed with BeautifulSoup when installed; `--render` uses a fresh, unauthenticated Playwright Chromium session for JavaScript-rendered pages. The browser blocks images/media/fonts and rejects non-public request destinations. Chromium is a separate Playwright browser install (see setup below).
- robots.txt is checked before fetching, including after cross-origin redirects; the fetch is refused when robots disallows it or its policy cannot be checked (a 404 robots.txt is treated as no published rules). Operators must also respect platform terms, copyright, privacy, and rate limits. Do not ingest personal data, private/login-only posts, or gated content. Do not bypass CAPTCHA, access controls, or anti-bot measures. For social platforms, prefer official APIs and fetch a public page only when the platform permits it. The intake processes only the URLs explicitly supplied (up to 25 per command); it never follows page links or crawls profiles/feeds.
- The SQLite knowledge base is local in `runs/domain_knowledge.sqlite3` and is excluded from Git. Back it up separately if needed; hosted deployments with ephemeral storage need external persistence before relying on it.

To search reviewed material from a terminal:

```bash
python -m tools.knowledge search "accessible data analysis"
```
