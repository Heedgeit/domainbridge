"""Review-gated public-source intake and retrieval for DomainBridge.

Fetched pages always start pending review; only human-approved documents are retrievable.
The crawler is intentionally single-page/per-URL (no link traversal, logins, or bypasses).
"""
import html
import ipaddress
import re
import socket
import sqlite3
import threading
import time
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from . import config
from .database import PostgresDatabase

try:
    from bs4 import BeautifulSoup
except ImportError:  # Allows the app to run in an older environment; requirements.txt installs BS4.
    BeautifulSoup = None

DB_PATH = config.DATABASE_URL or (config.ROOT / "runs" / "domain_knowledge.sqlite3")
MAX_BYTES = 1_000_000
MAX_TEXT = 40_000
ROBOTS_MAX_BYTES = 256_000
USER_AGENT = "DomainBridgeKnowledgeBot/1.0 (public educational knowledge; contact: repository maintainers)"
ROBOTS_AGENT = "DomainBridgeKnowledgeBot"
ROBOTS_TTL_SECONDS = 3600
MIN_HOST_INTERVAL_SECONDS = 1.0
_ROBOTS_CACHE = {}
_LAST_HOST_FETCH = {}


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in {"p", "br", "div", "li", "h1", "h2", "h3"} and not self.skip:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _public_url(url):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Only public HTTP(S) URLs without embedded credentials are allowed.")
    host = p.hostname.lower().rstrip(".")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("Local and private network hosts are not allowed.")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80))]
        except OSError as e:
            raise ValueError("The source host could not be resolved.") from e
    if not addresses or any(not x.is_global for x in addresses):
        raise ValueError("Local and private network hosts are not allowed.")
    return url


class _SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _public_url(urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    return build_opener(_SafeRedirect())


def _read_public(url, timeout=8, max_bytes=MAX_BYTES):
    url = _public_url(url)
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain,application/xhtml+xml;q=0.9"})
    try:
        with _opener().open(req, timeout=timeout) as response:
            final_url = _public_url(response.geturl())
            content_type = response.headers.get_content_type()
            body = response.read(max_bytes + 1)
            charset = response.headers.get_content_charset() or "utf-8"
            headers = response.headers
    except HTTPError:
        # Keep status codes available to robots.txt policy handling (notably 404).
        raise
    except (URLError, TimeoutError) as e:
        raise ValueError(f"Could not fetch source: {e}") from e
    if len(body) > max_bytes:
        raise ValueError(f"Response is larger than the {max_bytes:,}-byte safety limit.")
    return final_url, body, content_type, charset, headers


def _origin(url):
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def _polite_delay(url):
    origin = _origin(url)
    now = time.monotonic()
    last = _LAST_HOST_FETCH.get(origin)
    if last is not None and now - last < MIN_HOST_INTERVAL_SECONDS:
        time.sleep(MIN_HOST_INTERVAL_SECONDS - (now - last))
    _LAST_HOST_FETCH[origin] = time.monotonic()


def robots_allowed(url, timeout=5):
    """Return robots.txt permission; fail closed if policy cannot be checked."""
    url = _public_url(url)
    robots_url = _origin(url) + "/robots.txt"
    cached = _ROBOTS_CACHE.get(robots_url)
    if cached and cached[0] > time.monotonic():
        parser = cached[1]
        return parser is None or parser.can_fetch(ROBOTS_AGENT, url)
    try:
        final_url, body, _ctype, charset, _headers = _read_public(robots_url, timeout, ROBOTS_MAX_BYTES)
        parser = RobotFileParser(final_url)
        parser.parse(body.decode(charset, errors="replace").splitlines())
        allowed = parser.can_fetch(ROBOTS_AGENT, url)
    except HTTPError as e:
        # A missing robots file means no published restrictions. Other failures fail closed.
        if e.code == 404:
            parser, allowed = None, True
        else:
            parser = RobotFileParser(robots_url)
            parser.disallow_all = True
            allowed = False
    except Exception:
        parser = RobotFileParser(robots_url)
        parser.disallow_all = True
        allowed = False
    _ROBOTS_CACHE[robots_url] = (time.monotonic() + ROBOTS_TTL_SECONDS, parser)
    return allowed


def _html_text(source):
    if BeautifulSoup is None:
        parser = _Text()
        parser.feed(source)
        return " ".join(parser.parts), ""
    soup = BeautifulSoup(source, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for node in soup.select("script,style,noscript,svg,nav,footer,header,aside,form,button,template"):
        node.decompose()
    main = soup.select_one("main, article, [role=main]") or soup.body or soup
    return main.get_text(" ", strip=True), title


def _render_public(url, timeout=12):
    """Render one JS page with a fresh, unauthenticated browser; block non-public requests."""
    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        raise ValueError("Playwright isn't installed. Install requirements.txt, then run `playwright install chromium`.") from e

    async def render():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(user_agent=USER_AGENT, service_workers="block", accept_downloads=False)
                page = await context.new_page()

                async def guard(route):
                    request = route.request
                    if request.resource_type in {"image", "media", "font"}:
                        await route.abort()
                        return
                    try:
                        _public_url(request.url)
                        if not robots_allowed(request.url, timeout=3):
                            await route.abort()
                            return
                    except ValueError:
                        await route.abort()
                        return
                    await route.continue_()

                await page.route("**/*", guard)
                response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                if response and response.status >= 400:
                    raise ValueError(f"Source returned HTTP {response.status}.")
                await page.wait_for_timeout(900)
                final_url = _public_url(page.url)
                source = await page.content()
                if len(source.encode("utf-8")) > MAX_BYTES:
                    raise ValueError("Rendered page is larger than the 1 MB safety limit.")
                return final_url, source
            finally:
                await browser.close()

    try:
        import asyncio
        return asyncio.run(render())
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Could not render public page with Playwright: {type(e).__name__}: {e}") from e


def fetch_public_document(url, timeout=8, render=False, respect_robots=True):
    """Fetch one public page and return (final_url, readable_text, title, method).

    `render=True` opts into JS rendering; it never logs in, solves challenges, or bypasses
    access controls. robots.txt is respected for both static and rendered requests.
    """
    url = _public_url(url)
    if respect_robots and not robots_allowed(url, timeout=min(timeout, 5)):
        raise ValueError("robots.txt disallows this fetch (or its policy could not be checked).")
    _polite_delay(url)
    if render:
        final_url, source = _render_public(url, timeout)
        content_type, charset, method = "text/html", "utf-8", "playwright"
    else:
        final_url, raw, content_type, charset, _headers = _read_public(url, timeout, MAX_BYTES)
        if content_type not in ("text/html", "text/plain", "application/xhtml+xml"):
            raise ValueError("Only HTML and plain-text sources are supported.")
        source = raw.decode(charset, errors="replace")
        method = "beautifulsoup" if BeautifulSoup is not None and content_type != "text/plain" else "static-text"
    if respect_robots and _origin(final_url) != _origin(url) and not robots_allowed(final_url, timeout=min(timeout, 5)):
        raise ValueError("The redirected destination disallows this fetch under its robots.txt policy.")
    if content_type == "text/plain":
        text, title = source, ""
    else:
        text, title = _html_text(source)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()[:MAX_TEXT]
    if len(text) < 100:
        raise ValueError("The page did not contain enough readable text to index.")
    return final_url, text, title[:300], method


def fetch_public(url, timeout=8):
    """Backward-compatible static fetch helper returning (final_url, text)."""
    final_url, text, _title, _method = fetch_public_document(url, timeout=timeout, render=False)
    return final_url, text


class KnowledgeBase:
    def __init__(self, path=None):
        self.path = str(path or DB_PATH)
        self._pg = None
        self._pg_lock = threading.Lock()
        self._init()

    def _connect(self):
        if self.path.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            if self._pg is None:
                with self._pg_lock:
                    if self._pg is None:
                        self._pg = PostgresDatabase(self.path, thread_local=True, max_size=4)
            return self._pg
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _init(self):
        with self._connect() as db:
            if self.path.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
                db.executescript("""CREATE TABLE IF NOT EXISTS documents (
                    id BIGSERIAL PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
                    publisher TEXT NOT NULL DEFAULT '', source_type TEXT NOT NULL DEFAULT 'unspecified',
                    published_at TEXT NOT NULL DEFAULT '', fetched_at TEXT NOT NULL, text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', reviewer_note TEXT NOT NULL DEFAULT '',
                    fetch_method TEXT NOT NULL DEFAULT 'static-text');
                    ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_type TEXT NOT NULL DEFAULT 'unspecified';
                    ALTER TABLE documents ADD COLUMN IF NOT EXISTS fetch_method TEXT NOT NULL DEFAULT 'static-text';""")
            else:
                db.execute("""CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
                    publisher TEXT NOT NULL DEFAULT '', source_type TEXT NOT NULL DEFAULT 'unspecified',
                    published_at TEXT NOT NULL DEFAULT '', fetched_at TEXT NOT NULL, text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', reviewer_note TEXT NOT NULL DEFAULT '',
                    fetch_method TEXT NOT NULL DEFAULT 'static-text')""")
                columns = {r[1] for r in db.execute("PRAGMA table_info(documents)")}
                if "source_type" not in columns:
                    db.execute("ALTER TABLE documents ADD COLUMN source_type TEXT NOT NULL DEFAULT 'unspecified'")
                if "fetch_method" not in columns:
                    db.execute("ALTER TABLE documents ADD COLUMN fetch_method TEXT NOT NULL DEFAULT 'static-text'")

    def add_url(self, url, title=None, publisher="", published_at="", source_type="unspecified", render=False):
        """Fetch and queue as pending. Never auto-approve external material."""
        if source_type not in {"official", "research", "practitioner", "news", "other", "unspecified"}:
            raise ValueError("Unsupported source type.")
        final_url, text, page_title, method = fetch_public_document(url, render=render)
        title = (title or page_title or urlparse(final_url).hostname or "Public source").strip()[:300]
        with self._connect() as db:
            cur = db.execute("""INSERT INTO documents(url,title,publisher,source_type,published_at,fetched_at,text,status,fetch_method)
                VALUES(?,?,?,?,?,?,?, 'pending', ?) ON CONFLICT(url) DO UPDATE SET title=excluded.title,
                publisher=excluded.publisher,source_type=excluded.source_type,published_at=excluded.published_at,
                fetched_at=excluded.fetched_at,text=excluded.text,status='pending',reviewer_note='',fetch_method=excluded.fetch_method
                RETURNING id""",
                (final_url, title, publisher[:300], source_type, published_at[:80], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), text, method))
            return cur.fetchone()["id"]

    def set_status(self, doc_id, status, reviewer_note=""):
        if status not in {"approved", "rejected", "pending"}:
            raise ValueError("Status must be approved, rejected, or pending.")
        if status == "approved" and not reviewer_note.strip():
            raise ValueError("Approval requires a review note describing quality and claim checks.")
        with self._connect() as db:
            cur = db.execute("UPDATE documents SET status=?,reviewer_note=? WHERE id=?", (status, reviewer_note[:1000], int(doc_id)))
            if not cur.rowcount:
                raise KeyError(doc_id)

    def list_documents(self, status=None):
        with self._connect() as db:
            query = "SELECT * FROM documents"
            args = ()
            if status:
                query += " WHERE status=?"
                args = (status,)
            rows = db.execute(query + " ORDER BY id", args).fetchall()
        return [dict(r) for r in rows]

    def retrieve(self, query, limit=3, min_score=0.08):
        """Simple transparent token retrieval over approved sources only."""
        terms = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
        if not terms:
            return []
        with self._connect() as db:
            docs = db.execute("SELECT id,url,title,publisher,source_type,published_at,fetched_at,fetch_method,text FROM documents WHERE status='approved'").fetchall()
        hits = []
        for row in docs:
            text = row["text"]
            tokens = re.findall(r"[a-z0-9]{3,}", text.lower())
            if not tokens:
                continue
            counts = {t: tokens.count(t) for t in terms}
            score = sum(min(1.0, counts[t] / 3) for t in terms) / len(terms)
            if score >= min_score:
                sentences = re.split(r"(?<=[.!?])\s+", text)
                excerpt = max(sentences, key=lambda s: sum(1 for t in terms if t in s.lower()), default=text)[:500]
                hits.append((score, {"id": row["id"], "url": row["url"], "title": row["title"],
                    "publisher": row["publisher"], "source_type": row["source_type"],
                    "published_at": row["published_at"], "fetched_at": row["fetched_at"],
                    "fetch_method": row["fetch_method"], "excerpt": excerpt}))
        return [h for _, h in sorted(hits, key=lambda x: x[0], reverse=True)[:max(1, min(limit, 10))]]


def format_sources(hits):
    return "\n".join(f"[{i}] {h['title']} — {h['publisher'] or urlparse(h['url']).hostname} ({h['source_type']}; {h.get('fetch_method', 'source')}; fetched {h['fetched_at'][:10]})\n  {h['excerpt']}\n  {h['url']}" for i, h in enumerate(hits, 1))
