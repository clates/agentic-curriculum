"""Trusted sources: an allowlist of publishers, and fetching their pages as plain text.

Each fetched page is stored whole with its URL, publisher, revision (Wikipedia) or fetch date,
and a sha256 of the text, so a quote can be checked against exactly what was read. Only page
titles and URLs leave the machine; no child's data ever does. Wikipedia and Simple English
Wikipedia are one publisher. Britannica is not on the list (no open API, and its terms forbid
automated reading).

``FACT_SOURCE_BASE_URL`` redirects every request to another host (tests point it at a local
stub). Pages are cached on disk (``FACT_SOURCE_CACHE``) so a re-run reads the same text.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

USER_AGENT = "worksheet-fact-check/0.1 (educational fact checking; python-urllib)"
MAX_BYTES = 3_000_000


@dataclass(frozen=True)
class Publisher:
    id: str
    name: str
    hosts: tuple[str, ...]
    kind: str  # "mediawiki" or "html"
    note: str = ""


# The allowlist. A publisher is one editorial body: English and Simple Wikipedia share one. Hosts
# that refuse automated reading (HTTP 403) or whose terms forbid it are left off.
PUBLISHERS: tuple[Publisher, ...] = (
    Publisher(
        "wikipedia",
        "Wikipedia",
        (
            "en.wikipedia.org",
            "simple.wikipedia.org",
        ),
        "mediawiki",
        "English and Simple English Wikipedia count as one publisher",
    ),
    Publisher(
        "openstax",
        "OpenStax (Rice University textbooks)",
        ("openstax.org",),
        "html",
        "free textbooks, e.g. https://openstax.org/books/astronomy-2e/pages/9-1-general-properties-of-the-moon, https://openstax.org/books/principles-economics-3e/pages/1-1-what-is-economics-and-why-is-it-important, https://openstax.org/books/biology-2e/pages/...",
    ),
    Publisher(
        "natgeo-education",
        "National Geographic Education",
        ("education.nationalgeographic.org",),
        "html",
        "encyclopedic entries, e.g. https://education.nationalgeographic.org/resource/fossil/",
    ),
    Publisher(
        "adw",
        "Animal Diversity Web (University of Michigan)",
        ("animaldiversity.org",),
        "html",
        "species and group accounts: https://animaldiversity.org/accounts/<Genus_species>/, or a group's scientific name, e.g. https://animaldiversity.org/accounts/Aves/",
    ),
    Publisher(
        "audubon",
        "Audubon",
        ("www.audubon.org",),
        "html",
        "North American birds: https://www.audubon.org/field-guide/bird/<common-name>, e.g. american-robin",
    ),
    Publisher(
        "mdc",
        "Missouri Department of Conservation",
        ("mdc.mo.gov",),
        "html",
        "plants and animals: https://mdc.mo.gov/discover-nature/field-guide/<common-name>",
    ),
    Publisher(
        "virginia-dwr",
        "Virginia Department of Wildlife Resources",
        ("dwr.virginia.gov",),
        "html",
        "Virginia wildlife: https://dwr.virginia.gov/wildlife/information/<common-name>/",
    ),
    Publisher(
        "nhm",
        "Natural History Museum, London",
        ("www.nhm.ac.uk",),
        "html",
        "https://www.nhm.ac.uk/discover/what-is-a-fossil.html, https://www.nhm.ac.uk/discover/dino-directory/<name>.html",
    ),
    Publisher(
        "amnh",
        "American Museum of Natural History",
        ("www.amnh.org",),
        "html",
        "e.g. https://www.amnh.org/dinosaurs/dinosaur-facts",
    ),
    Publisher(
        "ucmp",
        "UC Museum of Paleontology (Berkeley)",
        ("ucmp.berkeley.edu",),
        "html",
        "e.g. https://ucmp.berkeley.edu/diapsids/dinosaur.html",
    ),
    Publisher(
        "nps",
        "US National Park Service",
        ("www.nps.gov",),
        "html",
        "e.g. https://www.nps.gov/subjects/fossils/what-is-a-fossil.htm",
    ),
    Publisher(
        "nasa",
        "NASA",
        (
            "science.nasa.gov",
            "www.nasa.gov",
            "spaceplace.nasa.gov",
        ),
        "html",
        "e.g. https://science.nasa.gov/moon/facts/, https://spaceplace.nasa.gov/moon-phases/en/",
    ),
    Publisher(
        "fda",
        "US Food and Drug Administration",
        ("www.fda.gov",),
        "html",
        "e.g. https://www.fda.gov/food/buy-store-serve-safe-food/safe-food-handling",
    ),
    Publisher(
        "sba",
        "US Small Business Administration",
        ("www.sba.gov",),
        "html",
        "e.g. https://www.sba.gov/business-guide/launch-your-business/apply-licenses-permits",
    ),
    Publisher(
        "irs",
        "US Internal Revenue Service",
        ("www.irs.gov",),
        "html",
        "small-business tax pages",
    ),
    Publisher(
        "virginia-gov",
        "Commonwealth of Virginia",
        (
            "www.tax.virginia.gov",
            "law.lis.virginia.gov",
            "www.vdh.virginia.gov",
        ),
        "html",
        "e.g. https://www.tax.virginia.gov/retail-sales-and-use-tax",
    ),
    Publisher(
        "usa-gov",
        "USA.gov",
        ("www.usa.gov",),
        "html",
        "e.g. https://www.usa.gov/start-business",
    ),
    Publisher(
        "econlib",
        "Library of Economics and Liberty",
        ("www.econlib.org",),
        "html",
        "economics encyclopedia: https://www.econlib.org/library/Enc/OpportunityCost.html",
    ),
)


def publisher_for(url: str) -> Publisher | None:
    host = urllib.parse.urlsplit(url).hostname or ""
    return next((p for p in PUBLISHERS if host in p.hosts), None)


@dataclass
class Source:
    id: str
    publisher: str  # Publisher.id
    publisher_name: str
    site: str  # host
    title: str
    url: str
    revision: str | None  # Wikipedia revision id, else None
    fetched_at: str
    sha256: str
    text: str = field(repr=False)

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("text")
        d["chars"] = len(self.text)
        return d


class FetchError(Exception):
    pass


def _redirect(url: str) -> str:
    base = os.environ.get("FACT_SOURCE_BASE_URL")
    if not base:
        return url
    parts = urllib.parse.urlsplit(url)
    return (
        base.rstrip("/")
        + "/"
        + parts.netloc
        + parts.path
        + ("?" + parts.query if parts.query else "")
    )


def _cache_dir() -> Path | None:
    env = os.environ.get("FACT_SOURCE_CACHE")
    return Path(env) if env else None


def http_get(url: str, timeout: float = 30.0) -> bytes:
    cache = _cache_dir()
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    if cache and (cache / key).exists():
        return (cache / key).read_bytes()
    req = urllib.request.Request(_redirect(url), headers={"User-Agent": USER_AGENT})
    try:
        deadline = time.monotonic() + timeout  # a host that trickles must not hold the run
        with urllib.request.urlopen(req, timeout=min(timeout, 15.0)) as resp:  # noqa: S310
            chunks, size = [], 0
            while size < MAX_BYTES and (chunk := resp.read(65536)):
                chunks.append(chunk)
                size += len(chunk)
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{url} took longer than {timeout:.0f}s")
            body = b"".join(chunks)
    except Exception as exc:  # urllib raises several types; all mean "not fetched"
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / key).write_bytes(body)
    return body


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fetch_wikipedia(title: str, lang: str = "en", *, source_id: str) -> Source:
    """One article as plain text with its revision id, via the official MediaWiki API."""
    host = f"{lang}.wikipedia.org"
    q = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "extracts|revisions|info",
            "explaintext": 1,
            "redirects": 1,
            "titles": title,
            "rvprop": "ids|timestamp",
            "inprop": "url",
            "format": "json",
            "formatversion": 2,
        }
    )
    data = json.loads(http_get(f"https://{host}/w/api.php?{q}"))
    pages = (data.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing") or not pages[0].get("extract"):
        raise FetchError(f"no {lang} Wikipedia article {title!r}")
    page = pages[0]
    text = _clean_wiki(page["extract"])
    rev = (page.get("revisions") or [{}])[0]
    return Source(
        id=source_id,
        publisher="wikipedia",
        publisher_name="Wikipedia" if lang == "en" else "Simple English Wikipedia",
        site=host,
        title=page.get("title", title),
        url=page.get("fullurl") or f"https://{host}/wiki/{urllib.parse.quote(title)}",
        revision=str(rev.get("revid")) if rev.get("revid") else None,
        fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
        sha256=_sha(text),
        text=text,
    )


def _clean_wiki(text: str) -> str:
    # Drop reference-like tail sections; keep headings as their own lines.
    text = re.split(
        r"\n==+ (?:References|See also|External links|Further reading|Notes) ==+\n", text
    )[0]
    text = re.sub(r"\n(==+) (.+?) \1\n", r"\n\n\2\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class _TextOut(HTMLParser):
    SKIP = {
        "script",
        "style",
        "nav",
        "header",
        "footer",
        "aside",
        "form",
        "noscript",
        "svg",
        "button",
    }
    BLOCK = {
        "p",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "dd",
        "dt",
        "div",
        "br",
        "section",
    }

    def __init__(self, main_only: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.main_only = main_only
        self.in_main = 0
        self.skip = 0
        self.parts: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main += 1
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "main" and self.in_main:
            self.in_main -= 1
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip and (self.in_main or not self.main_only):
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> tuple[str, str]:
    p = _TextOut(main_only="<main" in html)
    p.feed(html)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in "".join(p.parts).split("\n")]
    text = "\n".join(ln for ln in lines if ln)
    text = re.sub(r"\( ", "(", re.sub(r" ([),.;:])", r"\1", text))
    return p.title.strip(), text


def fetch_html(url: str, publisher: Publisher, *, source_id: str) -> Source:
    raw = http_get(url)
    title, text = html_to_text(raw.decode("utf-8", errors="replace"))
    # Reference lists and page furniture after the article are not evidence.
    text = re.split(r"\n(?:References|Contributors|Sources|Citations)\n", text)[0]
    if len(text) < 400:
        raise FetchError(f"page {url} has too little text ({len(text)} chars)")
    return Source(
        id=source_id,
        publisher=publisher.id,
        publisher_name=publisher.name,
        site=urllib.parse.urlsplit(url).hostname or "",
        title=title or url,
        url=url,
        revision=None,
        fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
        sha256=_sha(text),
        text=text,
    )


def fetch_source(ref: dict, *, source_id: str) -> Source:
    """``ref`` is {"wikipedia": title, "lang": "en"|"simple"} or {"url": ...} on an allowlisted host."""
    if ref.get("wikipedia"):
        lang = ref.get("lang") or "en"
        if lang not in ("en", "simple"):
            raise FetchError(f"Wikipedia language {lang!r} is not allowlisted")
        return fetch_wikipedia(ref["wikipedia"], lang, source_id=source_id)
    url = ref.get("url") or ""
    pub = publisher_for(url)
    if pub is None or not url.startswith("https://"):
        raise FetchError(f"{url!r} is not on the allowlist")
    if pub.kind == "mediawiki":
        title = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
        lang = "simple" if url.startswith("https://simple.") else "en"
        return fetch_wikipedia(title.replace("_", " "), lang, source_id=source_id)
    return fetch_html(url, pub, source_id=source_id)
