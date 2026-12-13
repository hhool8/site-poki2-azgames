#!/usr/bin/env python3
"""Generate azgames.poki2.online as a static site.

Design is the poki2.online stylesheet, unchanged: same CSS variables, same
nav/footer markup, same .featured-card / .site-card components. Only the
accent usage and the page bodies differ, because this site has no blog and a
much smaller catalogue.

Output (dist/):
  /                               home
  /play/<slug>/                   one page per game
  /category/<slug>/               one page per category (all games, no paging)
  /games/ + /games/page/N/        full catalogue, 48 per page
  /search/ + /search-index.json   client-side search
  /about /contact /privacy /terms /dmca
  /404.html, sitemap.xml, robots.txt, ads.txt, _headers
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
TPL = SRC / "templates"
DATA = ROOT / "data"
PWA = ROOT / "pwa"
DIST = ROOT / "dist"
MAIN_SITE_CSS = ROOT / "src" / "styles" / "main.css"
# main.css is a vendored copy of poki2.online's 04-source/css/style.css
# (copied 2026-11-24, sha256 8332286a784edbb10297631fbdf4df62cd1a0b4506bf6515ecbd4763114e210e).
# If the main portal's stylesheet changes, re-run `python3 tools/sync_main_css.py <path>` and rebuild.

# `NOW` was a hardcoded constant (`dt.date(2026, 11, 6)`), frozen on the day the
# site was rebuilt on the Poki2 design system. It then served two contradictory
# jobs: it stamped every sitemap <lastmod> with that date, AND it filled the
# copyright year. The first is a lie on any day after 11-06 — the 2026-11-24
# content batches rewrote 274 intros while every URL still advertised 11-06 —
# and the second would have printed a wrong copyright from 2027-01-01.
#
# They are now separated:
#   TODAY / NOW  — the real build date. Copyright and any "generated on" use it.
#   sitemap dates — derived per URL from a content-fingerprint history below.
# UTC is the single clock for both the builder and tools/check_lastmod_truthful.py.
# Using date.today() here let a GMT+8 build stamp 2026-11-25 while the UTC CI
# runner rejected that same date as future, blocking deploy (run 45449848113).
# The content change happened at 2026-11-24T17:xxZ, so the UTC date is truthful.
TODAY = dt.datetime.now(dt.timezone.utc).date()
NOW = TODAY

# Committed change history: {url_path: {hash, lastmod, v}}.
# Mirrors the play site's scripts/sitemap-lastmod.json so both sites answer
# "when did this page's content last change?" the same way.
LASTMOD_FILE = DATA / "sitemap-lastmod.json"
LASTMOD_FORMULA = 1

# IndexNow key for this domain only (deliberately different from
# poki2.online's key — per-site footprint isolation). The key file must live
# at <domain>/<key>.txt so search engines can verify submissions.
INDEXNOW_KEY = "b8dcde93c2db4806861deeb864a14922"
# Bing Webmaster verification — same user GUID as poki2.online's
# BingSiteAuth.xml: one Bing account, one user key, all owned sites.
BING_SITE_AUTH_USER = "78AADB21984CBE2A60AA3CCA6149D514"

CATEGORY_META = {
    "2-player-games": ("👥", "#a855f7", "One keyboard, two players — the games here expect a second person on the same machine."),
    "adventure-games": ("🗺️", "#22d3ee", "Exploration, quests and slow-burn progression rather than a single run."),
    "car-games": ("🚗", "#f97316", "Driving, drifting and traffic dodging, mostly one-thumb friendly."),
    "casual-games": ("🎮", "#38bdf8", "Short sessions, low pressure, easy to pick up between other things."),
    "clicker-games": ("🖱️", "#facc15", "Incremental games where the loop is the point: click, upgrade, repeat."),
    "io-games": ("🌐", "#34d399", "Arena games with short rounds and other people in them."),
    "kids-games": ("🧒", "#fb7185", "Simpler rules and gentler pacing, chosen with younger players in mind."),
    "puzzle-games": ("🧩", "#c084fc", "Logic, matching and spatial problems that reward thinking before clicking."),
    "shooting-games": ("🎯", "#f43f5e", "Aiming and reflexes — browser shooters rather than anything realistic."),
    "sports-games": ("🏆", "#fbbf24", "Football, basketball, golf and other sports compressed into short arcade rounds."),
}

CATEGORY_BLURB = {
    "2-player-games": "each one is playable on a single keyboard, so a second player only needs to sit down.",
    "adventure-games": "expect exploration and a bit of patience rather than a sixty-second round.",
    "car-games": "the emphasis is on handling and traffic rather than simulation.",
    "casual-games": "sessions are short and the controls are simple by design.",
    "clicker-games": "the loop is deliberately repetitive — that is the appeal, not a flaw.",
    "io-games": "rounds are short and the arena is shared with other players.",
    "kids-games": "rules are simple and the pacing is gentler than the action shelves.",
    "puzzle-games": "most reward thinking a move ahead rather than fast clicking.",
    "shooting-games": "aim and reaction time matter more than realism.",
    "sports-games": "the sport is compressed into short arcade rounds.",
}

# 2026-11-25 audit A2. The old build cut meta descriptions at character 155,
# which left 17 pages ending mid-phrase. These hand-written replacements are
# the single source of truth: they are imported by the verification tool, which
# checks the built HTML against them. Do not reintroduce a truncating generator.
# Every value must be a complete sentence of at most 155 characters.
GAME_DESCRIPTION_OVERRIDES = {
    "bitlife": "BitLife is a text-based life simulation. Make every decision from birth to death, and watch each choice shape a unique, unpredictable story.",
    "egg-race": "Egg Race is a winter drive with a fragile passenger. Steer over snow, balance the egg through bumps, and collect coins on the way down.",
    "idle-gold-miner": "Idle Gold Miner turns one shaft into a mining business. Click to dig, hire managers to work without you, and reinvest in mines and warehouses.",
    "merge-infinity": "Merge Infinity stretches the 2048 idea across a grid of lines. Connect matching numbers, chain merges, and push totals past every previous run.",
    "pacman-30th-anniversary": "Pacman 30th Anniversary is the classic arcade maze chase. Easy to learn, quick to replay, and still a fixture of popular game culture.",
    "paper-minecraft": "Paper Minecraft brings the sandbox to two dimensions. Explore blocky terrain, mine materials, craft tools, and build structures of your own.",
    "plants-vs-brainrots-online": "Plants vs Brainrots Online builds a defence from the ground up. Cultivate plants, place them to cover each lane, and keep zombies off the base.",
    "retro-bowl": "Retro Bowl puts an NFL franchise in your hands. Build your dream team, expand the roster, and handle the press while chasing a championship.",
    "steel-legion": "Steel Legion is tank combat on uneven ground. Drive the Cobra over hills, aim around the slope, and spend coins on upgrades before the Legion arrives.",
    "stickman-hook": "Stickman Hook is a physics-based swing game. Bounce and swing your stickman through challenging levels, then replay for a cleaner run.",
    "tetris": "Tetris is the timeless falling-block puzzle. Rotate and position Tetriminos to form uninterrupted horizontal lines and keep the stack from topping out.",
    "slope-rider-3d": "Slope Rider 3D takes the sled run into three dimensions. Trees, logs and gaps arrive without warning, and the best rewards sit on the riskiest lines.",
}

STATIC_DESCRIPTION_OVERRIDES = {
    "/about": "AZ Games is a free browser-game directory with 291 titles across 10 categories. Every game opens in one click, with no download or sign-up.",
    "/contact": "Contact AZ Games about a broken game, a copyright notice, advertising, or privacy. One address per topic keeps each message in the right place.",
    "/privacy": "How AZ Games handles data: no accounts or forms, standard server logs, advertising cookies with consent, and cookies set by embedded game providers.",
    "/terms": "The terms for using AZ Games: a free directory of third-party browser games, provided as-is, with acceptable-use rules and an advertising-funded model.",
    "/dmca": "How rights holders can submit a DMCA notice to AZ Games, what a valid notice must include, what happens next, and how to send a counter-notice.",
}

DESCRIPTION_LIMIT = 155
_TERMINAL = (".", "!", "?")


def checked_description(description: str, context: str) -> str:
    """Single gate for every meta description. Fails the build on regressions."""
    description = re.sub(r"\s+", " ", description).strip()
    if len(description) > DESCRIPTION_LIMIT or not description.endswith(_TERMINAL):
        raise SystemExit(
            f"description for {context} is not a complete sentence "
            f"of <= {DESCRIPTION_LIMIT} chars: {description!r}"
        )
    return description


def whole_sentences(text: str, limit: int = DESCRIPTION_LIMIT) -> str:
    """Longest whole-sentence prefix of text within limit; no mid-phrase cuts."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit and text.endswith(_TERMINAL):
        return text
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        candidate = f"{kept} {sentence}".strip()
        if len(candidate) <= limit:
            kept = candidate
        else:
            break
    return kept


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def pick(seq, seed: str, count: int) -> list:
    """Deterministic spread across a list: same seed always yields the same pick."""
    if not seq:
        return []
    if len(seq) <= count:
        return list(seq)
    step = len(seq) / count
    offset = int(hashlib.md5(seed.encode()).hexdigest(), 16) % max(1, int(step))
    return [seq[min(int(i * step) + offset, len(seq) - 1)] for i in range(count)]


# ---------------- sitemap lastmod: content fingerprint history ----------------
#
# The sitemap used to stamp TODAY on all 314 URLs (`today = NOW.isoformat()`).
# That describes the build, not the page: every rebuild re-dated pages nobody
# touched, and once NOW was frozen at 2026-11-06 it went the other way — 274
# rewritten intros still advertised 11-06. Google reads <lastmod> as "this
# content changed", so a wrong date in either direction wastes crawl budget.
#
# Now each URL carries a fingerprint of its rendered HTML:
#   same hash    -> keep the previous date
#   changed hash -> today
#   never seen   -> the source's own date when the caller knows one, else flagged

# Masked before hashing. The build is currently deterministic (verified: two runs
# give identical dist/), so this guards against a future step injecting a
# timestamp or per-run asset hash — the defect that made the play site's checker
# report permanent drift.
_VOLATILE = (
    (re.compile(r'("dateModified"\s*:\s*)"[^"]*"'), r'\1""'),
    (re.compile(r'("datePublished"\s*:\s*)"[^"]*"'), r'\1""'),
    (re.compile(r'\?v=[0-9a-f]{6,}(?:-[0-9a-f]{6,})?'), '?v=__V__'),
)


def canonicalize_html(text: str) -> str:
    """Reduce a rendered page to the part that carries editorial meaning."""
    out = text
    for pattern, repl in _VOLATILE:
        out = pattern.sub(repl, out)
    out = re.sub(r">\s+<", "><", out)
    out = re.sub(r"\s+", " ", out)
    return out.strip()


def fingerprint(html_text: str) -> str:
    return hashlib.sha256(canonicalize_html(html_text).encode()).hexdigest()[:32]


class LastmodStore:
    """Per-URL change history, committed so it survives between builds."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self.data: dict[str, dict] = json.loads(path.read_text())
        except (OSError, ValueError):
            self.data = {}
        self.entries: dict[str, tuple[str, str]] = {}   # path -> (hash, lastmod)
        self.stats = {"kept": 0, "bumped": 0, "seeded": 0, "unknown": 0}
        self.unknown: list[str] = []

    def date_for(self, path: str, html_text: str, *, seed_date: str | None = None) -> str:
        digest = fingerprint(html_text)
        prev = self.data.get(path)

        if prev and prev.get("hash") == digest and prev.get("lastmod"):
            self.stats["kept"] += 1
            lastmod = prev["lastmod"]
        elif prev and prev.get("lastmod"):
            # Seen before, bytes differ: the content genuinely changed.
            self.stats["bumped"] += 1
            lastmod = TODAY.isoformat()
        elif seed_date:
            # First sighting, but the caller knows when this copy was authored
            # (e.g. the catalogue's own date). Better than inventing today.
            self.stats["seeded"] += 1
            lastmod = seed_date
        else:
            # First sighting with no provenance. Stamping today would recreate
            # the blanket re-date this change removes, so record the date but
            # list the path for a human to confirm or correct.
            self.stats["unknown"] += 1
            self.unknown.append(path)
            lastmod = TODAY.isoformat()

        self.entries[path] = (digest, lastmod)
        return lastmod

    def save(self) -> None:
        # Union the new entries with the old file so URLs that dropped out of the
        # sitemap scope keep their history — re-adding one later should not count
        # as "never seen".
        payload: dict[str, dict] = {}
        for path, (digest, lastmod) in self.entries.items():
            payload[path] = {"hash": digest, "lastmod": lastmod, "v": LASTMOD_FORMULA}
        for path, prev in self.data.items():
            if path not in payload and prev.get("lastmod"):
                payload[path] = prev
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")

        # Machine-readable record of how many dates were guessed. tools/
        # check_lastmod_truthful.py fails the build when this is non-zero, because
        # a guess that happens to look well-formed is still a false freshness
        # claim — the exact failure this whole mechanism exists to prevent.
        report = {
            "generated": TODAY.isoformat(),
            "formula": LASTMOD_FORMULA,
            "stats": dict(self.stats),
            "unknown": sorted(self.unknown),
        }
        (self.path.parent / "sitemap-lastmod-report.json").write_text(
            json.dumps(report, indent=1) + "\n"
        )


# One-time migration seed. On the first run after this change every URL is
# "never seen", and the seed decides what date each page starts with. Two dates
# are defensible here, and they are not the same date:
#   - pages whose copy was rewritten on 2026-11-24 -> 2026-11-24 (it really did)
#   - everything else -> 2026-11-06, the catalogue's own fetch date, which is
#     also the last full build before today
# Hardcoded rather than TODAY so a rebuild next week cannot move the seed and
# retroactively claim the copy is newer than it is. Once seeded, this constant
# never applies again — every URL has a history entry.
MIGRATION_SEED_DATE = "2026-11-24"
LEGACY_SITE_DATE = "2026-11-06"

# The catalogue as it stood before today's rewrite batches, used only to decide
# which slugs get which seed. Absent file -> every page falls back to the legacy
# date, which is still honest (it just under-claims today's rewrites).
PRE_BATCH_SNAPSHOT = DATA / ".catalog-pre-p1-batch1.json"


def seed_dates(catalog: dict) -> dict[str, str]:
    """slug -> the date its current `short` first appeared, by snapshot comparison."""
    try:
        original = {g["slug"]: g.get("short") for g in
                    json.loads(PRE_BATCH_SNAPSHOT.read_text())["games"]}
    except (OSError, ValueError, KeyError):
        return {}
    out = {}
    for game in catalog.get("games", []):
        slug = game.get("slug")
        if slug is None:
            continue
        authored_today = slug in original and original[slug] != game.get("short")
        out[slug] = MIGRATION_SEED_DATE if authored_today else LEGACY_SITE_DATE
    return out


class Site:
    def __init__(self) -> None:
        self.cfg = json.loads((SRC / "config.json").read_text())
        self.catalog = json.loads((DATA / "catalog.json").read_text())
        self.site = self.cfg["site"]
        self.ads = self.cfg["ads"]
        self.build = self.cfg["build"]
        self.domain = self.site["domain"].rstrip("/")

        self.games = [g for g in self.catalog["games"] if g["embed"]]
        self.by_slug = {g["slug"]: g for g in self.games}

        # Category membership comes from the live site's own category pages, so
        # it matches what visitors already expect from this domain.
        self.cats: list[dict] = []
        for cat in self.catalog["categories"]:
            members = [self.by_slug[s] for s in cat["games"] if s in self.by_slug]
            if not members:
                continue
            emoji, color, _ = CATEGORY_META.get(cat["slug"], ("🎮", "#22d3ee", ""))
            self.cats.append(
                {
                    "slug": cat["slug"],
                    "name": cat["name"],
                    "emoji": emoji,
                    "color": color,
                    "blurb": CATEGORY_META.get(cat["slug"], ("", "", "Browse the shelf."))[2],
                    "games": members,
                }
            )
        self.cats.sort(key=lambda c: -len(c["games"]))
        self.cat_by_slug = {c["slug"]: c for c in self.cats}

        self.base_tpl = (TPL / "base.html").read_text()
        self.home_tpl = (TPL / "home.html").read_text()
        self.game_tpl = (TPL / "game.html").read_text()
        self.list_tpl = (TPL / "list.html").read_text()
        self.static_tpl = (TPL / "static.html").read_text()
        self.search_tpl = (TPL / "search.html").read_text()

        # Asset version = short content hash. Without it, Cloudflare's edge
        # serves the previous style.css/app.js for up to a day after a deploy
        # (max-age=86400 on /css/*, and /app.js is cached too), which silently
        # keeps new markup styled with old CSS.
        css_source = (MAIN_SITE_CSS.read_text() + "\n\n" + (SRC / "styles" / "extra.css").read_text())
        js_source = (SRC / "js" / "app.js").read_text()
        self.css_source = css_source
        self.js_source = js_source
        self.asset_v = (
            hashlib.sha256(css_source.encode()).hexdigest()[:10]
            + "-"
            + hashlib.sha256(js_source.encode()).hexdigest()[:10]
        )

        self.written: list[tuple[str, str]] = []
        # Path -> lastmod for every URL that goes into the sitemap.
        self.lastmods: dict[str, str] = {}
        self.lastmod_store = LastmodStore(LASTMOD_FILE)
        self.seed_by_slug = seed_dates(self.catalog)
        # Site-wide pages (/, /about, /category/*, ...) have no per-game copy
        # history, so they seed at the last full build before today.
        self.site_seed = LEGACY_SITE_DATE

    # ---------------- shared chrome ----------------

    @property
    def adsense_loader(self) -> str:
        if not self.ads.get("enabled"):
            return ""
        client = self.ads["client"]
        return (
            '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
            f'?client={client}" crossorigin="anonymous"></script>'
        )

    def ad_slot(self, key: str) -> str:
        """Emit an ad unit only when a real slot id is configured.

        An empty <ins> reserves no space and pushes an unfilled request, which
        is worse than shipping no unit at all — so Auto ads carries the site
        until slot ids exist.
        """
        if not self.ads.get("enabled"):
            return ""
        slot = (self.ads.get("slots") or {}).get(key, "")
        if not slot:
            return ""
        return (
            '<div class="ad-slot"><ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{self.ads["client"]}" data-ad-slot="{slot}" '
            'data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "<script>(adsbygoogle=window.adsbygoogle||[]).push({});</script></div>"
        )

    def nav_categories(self) -> str:
        return "".join(
            f'<li><a href="/category/{c["slug"]}/">{esc(c["name"])}</a></li>' for c in self.cats
        )

    def footer_categories(self) -> str:
        return "".join(
            f'<li><a href="/category/{c["slug"]}/">{esc(c["name"])} ({len(c["games"])})</a></li>'
            for c in self.cats[:8]
        )

    def render(self, body: str, *, title: str, description: str, path: str,
               body_class: str = "", schema: str = "", og_type: str = "website",
               og_image: str = "/favicon.svg", head_extra: str = "",
               canonical: str | None = None, noindex: bool = False) -> str:
        # `canonical` and `noindex` exist for exactly one caller: the error page.
        # Measured 2026-12-04 — `/404.html` is 308-redirected by the platform to
        # `/404`, so a self-canonical at `/404.html` names an address no visitor
        # ends up on, and an error document should not compete as a page in its
        # own right. The apex host's 404.html already did this correctly
        # (`noindex,nofollow` + canonical to the root), so this mirrors it
        # instead of inventing a third convention.
        canonical = canonical if canonical is not None else (self.domain + path)
        out = self.base_tpl
        if noindex:
            head_extra = ('<meta name="robots" content="noindex, nofollow">'
                          + head_extra)
        replacements = {
            "{{TITLE}}": esc(title),
            "{{DESCRIPTION}}": esc(description),
            "{{CANONICAL}}": esc(canonical),
            "{{OG_TITLE}}": esc(title),
            "{{OG_TYPE}}": og_type,
            "{{OG_IMAGE}}": esc(self.domain + og_image),
            "{{SCHEMA}}": schema,
            "{{ADS_CLIENT}}": self.ads["client"],
            "{{ADSENSE_LOADER}}": self.adsense_loader,
            "{{SITE_NAME}}": esc(self.site["name"]),
            "{{BODY_CLASS}}": body_class,
            "{{NAV_CATEGORIES}}": self.nav_categories(),
            "{{FOOTER_CATEGORIES}}": self.footer_categories(),
            "{{GAME_COUNT}}": f"{len(self.games):,}",
            "{{ASSET_V}}": self.asset_v,
            "{{YEAR}}": str(NOW.year),
            "{{CONTENT}}": body,
        }
        for key, value in replacements.items():
            out = out.replace(key, value)
        if head_extra:
            out = out.replace("</head>", head_extra + "\n</head>")
        return out

    def write(self, path: str, html_text: str, *, priority: str = "0.6",
              changefreq: str = "weekly", sitemap: bool = True,
              file: str | None = None, seed_date: str | None = None) -> None:
        if file:
            target = DIST / file
        elif path == "/":
            target = DIST / "index.html"
        elif path.endswith("/"):
            target = DIST / path.lstrip("/") / "index.html"
        else:
            # Pages maps /about to /about.html and serves it as text/html.
            # An extensionless file would be served as octet-stream.
            target = DIST / (path.lstrip("/") + ".html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_text)
        # Fingerprint at the single write point so no page can skip registration.
        # Game pages seed from their own copy's authoring date; everything else
        # (home, categories, static pages) seeds from the last full build.
        if seed_date is None:
            m = re.fullmatch(r"/play/([^/]+)/", path)
            seed_date = self.seed_by_slug.get(m.group(1)) if m else self.site_seed
        self.lastmods[path] = self.lastmod_store.date_for(path, html_text, seed_date=seed_date)
        self.written.append((path, priority))
        if not sitemap:
            self.written.pop()

    # ---------------- components ----------------

    def card(self, game: dict, *, eager: bool = False) -> str:
        cat = self.cat_by_slug.get(game["category"])
        cat_name = cat["name"] if cat else "Games"
        loading = 'loading="eager"' if eager else 'loading="lazy"'
        return (
            f'<a class="featured-card" href="/play/{game["slug"]}/">'
            f'<img src="/img/game/{game["slug"]}.webp" alt="{esc(game["title"])} game cover" '
            f'width="400" height="400" {loading}>'
            f'<span class="featured-card-label">{esc(game["title"])}</span>'
            f'<span class="featured-card-src">{esc(cat_name)}</span></a>'
        )

    def category_card(self, cat: dict) -> str:
        desc = cat["blurb"]
        return (
            f'<a class="site-card" href="/category/{cat["slug"]}/" style="--card-color:{cat["color"]}">'
            '<div class="site-card-header">'
            f'<div class="site-card-icon">{cat["emoji"]}</div>'
            f'<span class="site-card-name">{esc(cat["name"])}</span>'
            f'<span class="site-card-status live">{len(cat["games"])} games</span>'
            "</div>"
            f'<p class="site-card-desc">{esc(desc)}</p>'
            f'<span class="site-card-cta cta-live">Browse {esc(cat["name"])} →</span>'
            "</a>"
        )

    # ---------------- pages ----------------

    def build_home(self) -> None:
        featured = pick(self.games, "home-featured", self.build["heroCount"])
        mid = len(self.games) // 2
        second = pick(self.games[mid:] + self.games[:mid], "home-second", self.build["heroCount"])

        body = self.home_tpl
        body = body.replace("{{FEATURED}}", "".join(self.card(g, eager=i < 6) for i, g in enumerate(featured)))
        body = body.replace("{{NEWEST}}", "".join(self.card(g) for g in second))
        body = body.replace("{{CATEGORY_CARDS}}", "".join(self.category_card(c) for c in self.cats))
        body = body.replace("{{AD_HOME}}", self.ad_slot("homeMid"))
        body = body.replace("{{GAME_COUNT}}", f"{len(self.games):,}")
        body = body.replace("{{CATEGORY_COUNT}}", str(len(self.cats)))

        title = f"AZ Games — {len(self.games)} Free Browser Games, A to Z | No Download"
        description = (
            f"Play {len(self.games)} free browser games at AZ Games: clicker, .io, puzzle, car, "
            "shooting, sports and 2-player titles. No download, no login, instant play."
        )
        schema = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "WebSite",
                "name": "AZ Games",
                "url": self.domain + "/",
                # No SearchAction: /search/ is client-side only and disallowed
                # in robots.txt, so advertising it to crawlers was a dead end.
            },
            separators=(",", ":"),
        )
        schema = f'<script type="application/ld+json">{schema}</script>'

        self.write("/", self.render(body, title=title, description=description, path="/",
                                    body_class="home-page", schema=schema,
                                    og_image="/img/og-cover.png"), priority="1.0")

    def game_copy(self, game: dict) -> dict:
        title = game["title"]
        cat = self.cat_by_slug.get(game["category"])
        cat_name = cat["name"] if cat else "games"

        intro = (game.get("short") or "").strip()
        if len(intro) < 40:
            intro = (game.get("meta") or "").split("|")[0].strip()
        if len(intro) < 40:
            intro = f"{title} is one of the {cat_name.lower()} on AZ Games, playable in the browser without an install."
        if not intro.endswith((".", "!", "?")):
            intro += "."

        variants = [
            (
                f"<ol><li>Open the page and press play — the game loads inside this page.</li>"
                f"<li>Use the mouse, the keyboard or the touchscreen, depending on what {esc(title)} expects.</li>"
                f"<li>Progress in {esc(title)} is kept by the game itself; closing the tab ends the session.</li></ol>"
            ),
            (
                f"<p>Press play above and {esc(title)} starts in the embedded player — there is no launcher and no "
                f"account step. Controls are the ones the game itself shows on its first screen; if nothing responds, "
                f"click once inside the game area so it receives keyboard focus.</p>"
            ),
            (
                f"<ul><li>Press play to load {esc(title)} in place.</li>"
                f"<li>Click inside the frame if the keyboard does not respond — the game needs focus first.</li>"
                f"<li>Fullscreen is available from the player; on phones, landscape gives the game more room.</li></ul>"
            ),
        ]
        idx = int(hashlib.md5(game["slug"].encode()).hexdigest(), 16) % len(variants)

        free = (
            f"Yes — {esc(title)} is free to play here and needs no account. There is nothing to install: "
            f"the game runs in the browser tab. AZ Games is ad-supported, which is what keeps the catalogue free; "
            f"the ad slots sit around the player, never on top of it."
        )

        # Per-game "good to know" paragraph from the catalog's notes field.
        # The final sentence is identical boilerplate across the whole catalogue
        # (site-internal duplication), so it is stripped before rendering.
        notes_raw = (game.get("notes") or "").strip()
        if notes_raw:
            sentences = [s.strip() for s in notes_raw.split(". ") if s.strip()]
            if sentences and "start instantly on AZ Games" in sentences[-1]:
                sentences = sentences[:-1]
            notes_raw = ". ".join(sentences)
            if notes_raw and not notes_raw.endswith((".", "!", "?")):
                notes_raw += "."
        notes_html = ""
        if notes_raw:
            notes_html = (
                f'<h2>Good to know about {esc(title)}</h2>\n    <p>{esc(notes_raw)}</p>'
            )

        # Per-game FAQ (3 Q&A pairs, self-written in the catalog), rendered as
        # headings + answers plus an FAQPage JSON-LD block.
        qs = game.get("faq") or []
        ans = game.get("faq_answers") or []
        faq_pairs = [(q.strip(), a.strip()) for q, a in zip(qs, ans) if q.strip() and a.strip()]
        faq_html = ""
        if faq_pairs:
            parts = [f"<h2>{esc(title)} FAQ</h2>"]
            for q, a in faq_pairs:
                parts.append(f"<h3>{esc(q)}</h3>\n    <p>{esc(a)}</p>")
            faq_html = "\n    ".join(parts)

        return {
            "intro": esc(intro) if "<" not in intro else intro,
            "how_to": variants[idx],
            "free": free,
            "notes_html": notes_html,
            "faq_html": faq_html,
            "faq_pairs": faq_pairs,
        }

    def build_game(self, game: dict) -> None:
        cat = self.cat_by_slug.get(game["category"])
        cat_name = cat["name"] if cat else "Games"
        cat_slug = cat["slug"] if cat else "casual-games"
        copy = self.game_copy(game)

        pool = [g for g in (cat["games"] if cat else self.games) if g["slug"] != game["slug"]]
        related = pick(pool, game["slug"], self.build["relatedCount"])

        # The category already appears in the meta bar above; a second chip for
        # the same fact is noise.
        meta_extra = ""

        body = self.game_tpl
        body = body.replace("{{TITLE}}", esc(game["title"]))
        body = body.replace("{{SLUG}}", game["slug"])
        body = body.replace("{{CAT_NAME}}", esc(cat_name))
        body = body.replace("{{CAT_SLUG}}", cat_slug)
        body = body.replace("{{EMBED}}", esc(game["embed"]))
        body = body.replace("{{META_EXTRA}}", meta_extra)
        body = body.replace("{{INTRO}}", copy["intro"])
        body = body.replace("{{HOW_TO}}", copy["how_to"])
        body = body.replace("{{FREE_LINE}}", copy["free"])
        body = body.replace("{{NOTES_SECTION}}", copy["notes_html"])
        body = body.replace("{{FAQ_SECTION}}", copy["faq_html"])
        body = body.replace("{{CAT_BLURB}}", esc(CATEGORY_BLURB.get(cat_slug, "the same shelf, different game.")))
        body = body.replace("{{EXTRA_SECTION}}", "")
        body = body.replace("{{RELATED}}", "".join(self.card(g) for g in related))
        body = body.replace("{{AD_UNDER_PLAYER}}", self.ad_slot("gameUnderPlayer"))

        title = f"{game['title']} — Play Free Online | AZ Games"
        # Meta description is derived from the (hand-edited) intro sentence at
        # build time. The catalog's pre-truncated `meta` field is NOT used: it
        # embeds mid-sentence ellipsis artifacts and used to carry a verbatim
        # copy of the source site's description.
        short_text = (game.get("short") or "").strip()
        override = GAME_DESCRIPTION_OVERRIDES.get(game["slug"])
        if override:
            description = override
        else:
            full_desc = f"Play {game['title']} free — no download, no login. {short_text}"
            if len(full_desc) <= DESCRIPTION_LIMIT and full_desc.endswith(_TERMINAL):
                description = full_desc
            elif len(short_text) <= DESCRIPTION_LIMIT and short_text.endswith(_TERMINAL):
                description = short_text
            else:
                description = whole_sentences(full_desc) or whole_sentences(short_text)
        if len(description) < 60:
            description = f"Play {game['title']} free in your browser — no download, no login. {cat_name} on AZ Games."
        description = checked_description(description, f"/play/{game['slug']}/")

        schema = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "VideoGame",
                "name": game["title"],
                "url": f"{self.domain}/play/{game['slug']}/",
                "image": f"{self.domain}/img/game/{game['slug']}.webp",
                "genre": cat_name,
                "gamePlatform": "Browser",
                "applicationCategory": "Game",
                "operatingSystem": "Any",
                "isFamilyFriendly": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            },
            separators=(",", ":"),
        )
        crumbs = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": self.domain + "/"},
                    {"@type": "ListItem", "position": 2, "name": cat_name, "item": f"{self.domain}/category/{cat_slug}/"},
                    {"@type": "ListItem", "position": 3, "name": game["title"],
                     "item": f"{self.domain}/play/{game['slug']}/"},
                ],
            },
            separators=(",", ":"),
        )
        schema_scripts = (
            f'<script type="application/ld+json">{schema}</script>'
            f'<script type="application/ld+json">{crumbs}</script>'
        )
        if copy["faq_pairs"]:
            faq_schema = json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a},
                        }
                        for q, a in copy["faq_pairs"]
                    ],
                },
                separators=(",", ":"),
            )
            schema_scripts += f'<script type="application/ld+json">{faq_schema}</script>'

        self.write(f"/play/{game['slug']}/",
                   self.render(body, title=title, description=description,
                               path=f"/play/{game['slug']}/", body_class="game-play-page",
                               schema=schema_scripts, og_type="article",
                               og_image=f"/img/game/{game['slug']}.webp"),
                   priority="0.8")

    def pagination(self, current: int, total: int) -> str:
        if total <= 1:
            return ""
        def href(n: int) -> str:
            return "/games/" if n == 1 else f"/games/page/{n}/"
        parts = []
        if current > 1:
            parts.append(f'<a href="{href(current - 1)}" rel="prev">← Prev</a>')
        shown = [n for n in range(1, total + 1) if n == 1 or n == total or abs(n - current) <= 1]
        last = 0
        for n in shown:
            if last and n - last > 1:
                parts.append('<span class="dots">…</span>')
            if n == current:
                parts.append(f'<span class="current" aria-current="page">{n}</span>')
            else:
                parts.append(f'<a href="{href(n)}">{n}</a>')
            last = n
        if current < total:
            parts.append(f'<a href="{href(current + 1)}" rel="next">Next →</a>')
        return f'<nav class="pagination" aria-label="Pagination">{"".join(parts)}</nav>'

    def build_categories(self) -> None:
        for cat in self.cats:
            body = self.list_tpl
            body = body.replace("{{CRUMB}}", esc(cat["name"]))
            body = body.replace("{{H1}}", f"{esc(cat['name'])} — {len(cat['games'])} Free Games")
            body = body.replace("{{SUB}}", esc(cat["blurb"]))
            body = body.replace("{{GRID}}", "".join(self.card(g) for g in cat["games"]))
            body = body.replace("{{PAGINATION}}", "")
            body = body.replace("{{AD_INLINE}}", self.ad_slot("listInline"))

            title = f"{cat['name']} — {len(cat['games'])} Free Games | AZ Games"
            description = f"Play {len(cat['games'])} free {cat['name'].lower()} in your browser on AZ Games. No download, no login, instant play."
            schema = json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "CollectionPage",
                    "name": cat["name"],
                    "url": f"{self.domain}/category/{cat['slug']}/",
                    "mainEntity": {
                        "@type": "ItemList",
                        "numberOfItems": len(cat["games"]),
                        "itemListElement": [
                            {"@type": "ListItem", "position": i, "url": f"{self.domain}/play/{g['slug']}/",
                             "name": g["title"]}
                            for i, g in enumerate(cat["games"], 1)
                        ],
                    },
                },
                separators=(",", ":"),
            )
            self.write(f"/category/{cat['slug']}/",
                       self.render(body, title=title, description=description,
                                   path=f"/category/{cat['slug']}/", body_class="category-page",
                                   schema=f'<script type="application/ld+json">{schema}</script>'),
                       priority="0.9")

    def build_all_games(self) -> None:
        size = self.build["pageSize"]
        total = max(1, (len(self.games) + size - 1) // size)
        for page in range(1, total + 1):
            chunk = self.games[(page - 1) * size: page * size]
            body = self.list_tpl
            body = body.replace("{{CRUMB}}", "All Games" if page == 1 else f"All Games · page {page}")
            h1 = f"All Games — {len(self.games)} Free Browser Games" if page == 1 else f"All Games — Page {page}"
            body = body.replace("{{H1}}", h1)
            sub = ("Every game on AZ Games, alphabetically — the same catalogue the categories are cut from."
                   if page == 1 else f"Page {page} of {total}.")
            body = body.replace("{{SUB}}", sub)
            body = body.replace("{{GRID}}", "".join(self.card(g) for g in chunk))
            body = body.replace("{{PAGINATION}}", self.pagination(page, total))
            body = body.replace("{{AD_INLINE}}", self.ad_slot("listInline"))

            path = "/games/" if page == 1 else f"/games/page/{page}/"
            title = f"All Games — {len(self.games)} Free Browser Games | AZ Games" if page == 1 else f"All Games — Page {page} — {len(self.games)} Free Browser Games | AZ Games"
            description = f"Browse all {len(self.games)} free browser games on AZ Games, A to Z. No download, no login."
            self.write(path, self.render(body, title=title, description=description, path=path,
                                         body_class="list-page"),
                       priority="0.9" if page == 1 else "0.5")

    def build_search(self) -> None:
        body = self.search_tpl
        body = body.replace("{{GAME_COUNT}}", f"{len(self.games):,}")
        body = body.replace("{{QUERY}}", "")
        body = body.replace("{{HINT}}", "Loading the catalogue…")
        body = body.replace("{{RESULTS}}", "")
        title = f"Search {len(self.games)} Games | AZ Games"
        description = "Search the AZ Games catalogue by name, category or genre. Results filter as you type."
        self.write("/search/", self.render(body, title=title, description=description, path="/search/",
                                           body_class="search-page"),
                   priority="0.4", sitemap=False)

        index = [
            {
                "s": g["slug"],
                "t": g["title"],
                "c": self.cat_by_slug[g["category"]]["name"] if g["category"] in self.cat_by_slug else "Games",
                "n": (g["title"] + " " + g.get("short", "") + " " +
                      (self.cat_by_slug[g["category"]]["name"] if g["category"] in self.cat_by_slug else "")).lower(),
            }
            for g in self.games
        ]
        (DIST / "search-index.json").write_text(json.dumps(index, separators=(",", ":")))

    def build_static(self) -> None:
        year = NOW.year
        email = self.site["email"]
        pages = {
            "/about": (
                "About AZ Games",
                f"""<p>AZ Games is an A-to-Z shelf of browser games. It exists for one reason: to make a
                browser game reachable in a single click. No launcher, no sign-up, no "install our app" wall.</p>
                <h2>What is on the site</h2>
                <p>{len(self.games)} games across {len(self.cats)} categories — clicker, .io, puzzle, car, shooting,
                sports, adventure, casual, kids and two-player titles. Every game page shows the game first and the
                information second: which shelf it belongs to, what it plays like, and what else is worth a look.</p>
                <h2>How the games run</h2>
                <p>Games are embedded in the page from the studios and distributors that publish them. Nothing is
                installed on your device. AZ Games does not claim ownership of the games themselves; if you are a
                rights holder and something is listed incorrectly, the <a href="/dmca">DMCA page</a> explains how to
                get it removed.</p>
                <h2>How the site is funded</h2>
                <p>Advertising. Ad slots sit around the player, never on top of it. What is collected, and how to
                opt out, is set out in the <a href="/privacy">privacy policy</a>.</p>
                <h2>Contact</h2>
                <p>Corrections, broken games and partnership questions: <a href="mailto:{email}">{email}</a>.</p>""",
            ),
            "/contact": (
                "Contact AZ Games",
                f"""<p>One address per topic, so messages land in the right place.</p>
                <h2>Broken or missing game</h2>
                <p>Tell us the game name and what happens when you press play:
                <a href="mailto:{email}">{email}</a>. Screenshots help.</p>
                <h2>Copyright</h2>
                <p>Rights holders should use the <a href="/dmca">DMCA page</a>, which lists exactly what a notice
                needs to contain.</p>
                <h2>Advertising and partnerships</h2>
                <p><a href="mailto:ads@poki2.online">ads@poki2.online</a></p>
                <h2>Privacy</h2>
                <p><a href="mailto:privacy@poki2.online">privacy@poki2.online</a></p>
                <p>We read everything, but a reply can take a few days.</p>""",
            ),
            "/privacy": (
                "Privacy Policy",
                f"""<p>Last updated: 6 November {year}.</p>
                <h2>What this policy covers</h2>
                <p>AZ Games (azgames.poki2.online) is a game directory. This page explains what is collected when you
                use it, and what is not.</p>
                <h2>What we collect</h2>
                <ul>
                  <li><strong>Nothing you type.</strong> There are no accounts, no comment forms and no newsletter on
                  this site. The search box filters locally, in your browser; the words you type are not sent to us.</li>
                  <li><strong>Standard server logs.</strong> Our host records IP address, user agent and requested URL
                  for security and abuse prevention.</li>
                  <li><strong>Advertising and measurement cookies</strong>, set by Google, described below.</li>
                </ul>
                <h2>Advertising</h2>
                <p>This site is supported by Google AdSense. Google and its partners may use cookies to serve ads based
                on your prior visits to this and other websites. You can opt out of personalised advertising in
                <a href="https://adssettings.google.com/" rel="noopener nofollow">Google Ads Settings</a>, or opt out of
                third-party vendor cookies at <a href="https://www.aboutads.info/choices/" rel="noopener nofollow">aboutads.info</a>.
                Visitors in the EEA, UK and Switzerland are shown a consent choice before personalised ads are used.</p>
                <h2>Embedded games</h2>
                <p>When you press play, the game loads from the studio or distributor that publishes it. That provider
                may set its own cookies and collect data under its own privacy policy, which we do not control. No
                game is loaded until you press play.</p>
                <h2>Children</h2>
                <p>The catalogue includes games suitable for younger players, but the site is not directed at children
                under 13 and we do not knowingly collect personal data from them.</p>
                <h2>Your rights</h2>
                <p>Requests about access, deletion or correction: <a href="mailto:privacy@poki2.online">privacy@poki2.online</a>.</p>""",
            ),
            "/terms": (
                "Terms of Use",
                f"""<p>Last updated: 6 November {year}. By using AZ Games you agree to these terms.</p>
                <h2>The service</h2>
                <p>AZ Games is a free directory of browser games. It is provided as-is, without warranty of any kind.
                Games may be changed or removed by their publishers at any time, and a listing here is not a promise
                that a game will always work.</p>
                <h2>Acceptable use</h2>
                <ul>
                  <li>Do not attempt to disrupt the site, scrape it at a rate that degrades service for others, or
                  bypass security controls.</li>
                  <li>Do not use the site where doing so would break local law.</li>
                  <li>Game content belongs to its publishers; nothing here grants you a licence to redistribute it.</li>
                </ul>
                <h2>Advertising</h2>
                <p>The site is funded by advertising. Blocking ads is allowed, but it is what pays for the catalogue.</p>
                <h2>Liability</h2>
                <p>To the extent permitted by law, AZ Games is not liable for indirect or consequential loss arising
                from use of the site or of any game linked from it.</p>
                <h2>Changes</h2>
                <p>These terms may be updated; the date above is the version in force.</p>""",
            ),
            "/dmca": (
                "Copyright & DMCA",
                f"""<p>AZ Games links to and embeds games published by third parties. It does not host game files.</p>
                <h2>If you are a rights holder</h2>
                <p>Send a notice to <a href="mailto:dmca@poki2.online">dmca@poki2.online</a> containing:</p>
                <ul>
                  <li>Identification of the copyrighted work you believe is infringed.</li>
                  <li>The exact URL on this site where the material appears.</li>
                  <li>Your name, address, telephone number and email address.</li>
                  <li>A statement that you have a good-faith belief the use is not authorised by the rights holder,
                  its agent or the law.</li>
                  <li>A statement, under penalty of perjury, that the information is accurate and that you are the
                  rights holder or authorised to act for them.</li>
                  <li>Your physical or electronic signature.</li>
                </ul>
                <h2>What happens next</h2>
                <p>Valid notices are actioned promptly: the listing is removed from the catalogue and from the sitemap.
                Because the games are embedded rather than hosted here, we may also need to pass the notice to the
                publisher that serves the file.</p>
                <h2>Counter-notice</h2>
                <p>If your listing was removed in error, the same address accepts counter-notices with the same level
                of detail.</p>""",
            ),
        }

        for path, (title, body_html) in pages.items():
            body = self.static_tpl
            body = body.replace("{{TITLE}}", esc(title))
            body = body.replace("{{BODY}}", body_html)
            plain = re.sub(r"<[^>]+>", " ", body_html)
            description = STATIC_DESCRIPTION_OVERRIDES.get(path) or whole_sentences(plain)
            description = checked_description(description, path)
            self.write(path, self.render(body, title=f"{title} | AZ Games", description=description,
                                         path=path, body_class="static-page"), priority="0.5",
                       file=path.lstrip("/") + ".html")

    def build_misc(self) -> None:
        # webmaster / IndexNow verification files
        (DIST / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY)
        (DIST / "BingSiteAuth.xml").write_text(
            '<?xml version="1.0"?>\n<users>\n'
            f"    <user>{BING_SITE_AUTH_USER}</user>\n"
            "</users>\n"
        )

        # 404
        body = '<div class="page-wrap"><h1>Page not found</h1><p>That game may have been renamed or removed. ' \
               'Try the full catalogue:</p><p><a class="btn btn-primary" href="/games/">Browse all games →</a></p></div>'
        (DIST / "404.html").write_text(
            self.render(body, title="Page not found | AZ Games", description="Page not found.",
                        path="/404.html", body_class="error-page",
                        canonical=self.domain + "/", noindex=True)
        )

        # sitemap — per-URL lastmod from the fingerprint history, not the build date
        urls = []
        for path, priority in self.written:
            urls.append(
                f"<url><loc>{self.domain}{path}</loc><lastmod>{self.lastmods[path]}</lastmod>"
                f"<changefreq>{'daily' if path == '/' else 'weekly'}</changefreq>"
                f"<priority>{priority}</priority></url>"
            )
        (DIST / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls) + "\n</urlset>\n"
        )

        # Named AI-crawler groups make the access policy explicit rather than
        # relying on a `*` fallthrough. The rules are identical on purpose:
        # every AI UA is welcome on game/category pages and kept out of the
        # client-side search route, exactly as before.
        ai_agents = (
            "GPTBot", "OAI-SearchBot", "ChatGPT-User",
            "ClaudeBot", "Claude-SearchBot", "Claude-User",
            "PerplexityBot", "Perplexity-User",
        )
        (DIST / "robots.txt").write_text(
            "".join(f"User-agent: {ua}\n" for ua in ai_agents)
            + "Allow: /\n"
            "Disallow: /search/\n"
            "\n"
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /search/\n"
            "\n"
            f"Sitemap: {self.domain}/sitemap.xml\n"
        )

        # llms.txt: a concise, canonical map for AI assistants. Static HTML is
        # already fully rendered, so this only needs to point at the real URLs.
        llms = [
            "# AZ Games",
            "",
            f"> {self.site['tagline']}. {len(self.games)} browser games across "
            f"{len(self.cats)} categories. No download, no login; games load in "
            "the page when the visitor presses play.",
            "",
            "AZ Games is a directory of browser games published by third-party "
            "studios. Game pages carry a short description, how-to notes, a "
            "three-question FAQ and structured data (VideoGame, BreadcrumbList, "
            "FAQPage). Category pages are collections; /games/ is the full A–Z "
            "catalogue.",
            "",
            "## Browse",
            "",
            f"- [All games]({self.domain}/games/)",
        ]
        for cat in self.cats:
            llms.append(f"- [{cat['name']}]({self.domain}/category/{cat['slug']}/)")
        llms += [
            "",
            "## Games",
            "",
        ]
        for game in self.games:
            llms.append(f"- [{game['title']}]({self.domain}/play/{game['slug']}/)")
        llms += [
            "",
            "## Site information",
            "",
            f"- [About]({self.domain}/about)",
            f"- [Contact]({self.domain}/contact) — {self.site['email']}",
            f"- [Privacy]({self.domain}/privacy)",
            f"- [Terms]({self.domain}/terms)",
            f"- [DMCA]({self.domain}/dmca)",
            f"- [Sitemap]({self.domain}/sitemap.xml)",
            "",
        ]
        (DIST / "llms.txt").write_text("\n".join(llms))

        if self.ads.get("enabled"):
            (DIST / "ads.txt").write_text(
                f"google.com, {self.site['adsTxtPub']}, DIRECT, {self.site['adsTxtAuth']}\n"
            )
            # app-ads.txt covers the mobile-app side of the same AdSense account.
            # Keep the body byte-identical to poki2.online / play.poki2.online so
            # the network serves one consistent authorized-seller list.
            pubs = self.site.get("appAdsPubs") or [self.site["adsTxtPub"]]
            (DIST / "app-ads.txt").write_text(
                "# app-ads.txt for mobile apps — list authorized ad sources for apps\n"
                "# Replace or extend entries below with app-specific package identifiers if needed\n"
                + "".join(
                    f"google.com, {p}, DIRECT, {self.site['adsTxtAuth']}\n" for p in pubs
                )
            )

        # HTML: edge TTL only (s-maxage); no browser max-age, so a visitor can
        # never serve stale HTML from disk after a deploy. A zone-level Cache
        # Rule must also include this host for Pages to store text/html at the
        # edge (same two-part requirement as apex and play). Pages matches
        # these patterns against the REQUEST path and normalises `/` to
        # /index.html, so both are listed; extensionless static pages and the
        # trailing-slash pretty URLs each need their own block. Do not put
        # Cache-Control in `/*`: Pages concatenates headers when two blocks
        # match one request, which produces a doubled directive.
        HTML_CACHE = "  Cache-Control: public, s-maxage=3600, stale-while-revalidate=86400\n"
        html_paths = (
            "/", "/index.html",
            "/play/*", "/category/*",
            # `/games/*` covers /games/ and /games/page/N/; adding an exact
            # /games/ block would match the same request twice and duplicate
            # Cache-Control (Pages concatenates headers from matching blocks).
            "/games", "/games/*",
            "/about", "/contact", "/privacy", "/terms", "/dmca",
        )
        header_lines = [
            "# AZ Games — Cloudflare Pages headers\n",
            "/*\n",
            "  Strict-Transport-Security: max-age=31536000; includeSubDomains\n",
            "  X-Content-Type-Options: nosniff\n",
            "  Referrer-Policy: strict-origin-when-cross-origin\n",
            "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n",
            "\n",
        ]
        for path in html_paths:
            header_lines.append(f"{path}\n{HTML_CACHE}\n")
        header_lines += [
            "/img/*\n",
            "  Cache-Control: public, max-age=604800, stale-while-revalidate=86400\n",
            "\n",
            "/css/*\n",
            "  Cache-Control: public, max-age=86400\n",
            "\n",
            "/search-index.json\n",
            "  Cache-Control: public, max-age=3600\n",
        ]
        # /search/ stays uncached: it is client-side only, disallowed in robots,
        # and has no value as a cached edge copy.
        (DIST / "_headers").write_text("".join(header_lines))

        # Old paths on this domain: the previous build served .html static pages
        # and /images/games/*.png covers. Legacy game URLs still receive Bing
        # search impressions (Bing WMT page stats 2026-11-24), so each one is
        # mapped to its current /play/<slug>/ page instead of 404ing.
        legacy_slugs = [
            "merge-infinity", "run-3", "crossy-road", "tetris", "kitten-defense",
        ]
        legacy_lines = "".join(
            f"/play/{s}.html /play/{s}/ 301\n" for s in legacy_slugs
        )
        (DIST / "_redirects").write_text(
            "/index.html / 301\n"
            "/blog.html /games/ 301\n"
            "/blog/ /games/ 301\n"
            "/games/page/1/ /games/ 301\n"
            + legacy_lines
        )

        # assets
        (DIST / "css").mkdir(exist_ok=True)
        css = self.css_source
        (DIST / "css" / "style.css").write_text(css)
        (DIST / "app.js").write_text(self.js_source)

        # PWA assets (manifest + service worker + icons) shipped from pwa/.
        if PWA.is_dir():
            for pwa_file in PWA.glob("*"):
                if pwa_file.is_file():
                    shutil.copy2(pwa_file, DIST / pwa_file.name)
            icon_src = PWA / "icons"
            if icon_src.is_dir():
                icon_dst = DIST / "icons"
                icon_dst.mkdir(exist_ok=True)
                for icon in icon_src.glob("*.png"):
                    shutil.copy2(icon, icon_dst / icon.name)

        (DIST / "favicon.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="AZ Games">'
            '<rect width="64" height="64" rx="14" fill="#0b0b18"/>'
            '<path d="M13 46 L24 18 h6 l11 28 h-6.2 l-2.4-6.6 H21.6 L19.2 46 z" fill="#22d3ee"/>'
            '<path d="M23.4 34.4 h7.2 L27 24.8 z" fill="#0b0b18"/>'
            '<path d="M40 20 h16 v5.2 L45.8 41.2 H56 V46 H39.4 v-5.2 L50.8 24.8 H40 z" fill="#a855f7"/>'
            "</svg>"
        )

        # Social preview: a 1200x630 PNG assembled from this site's own covers
        # by tools/make_og_cover.py. It is served under /img/* so the existing
        # 7-day image cache header applies; the default og:image points here
        # for every page that has no game-specific cover of its own.
        img_dir = DIST / "img" / "game"
        if img_dir.exists():
            shutil.rmtree(img_dir)
        img_dir.mkdir(parents=True)

        og_cover = DATA / "og-cover.png"
        if not og_cover.is_file():
            raise SystemExit(f"missing social preview image: {og_cover}")
        shutil.copy2(og_cover, DIST / "img" / "og-cover.png")

        for webp in (DATA / "img").glob("*.webp"):
            shutil.copy2(webp, img_dir / webp.name)

    def stamp_service_worker(self) -> None:
        """Rewrite the service worker's cache name from the bytes it caches.

        Why this must happen in the build (measured 2026-12-13): pwa/sw.js was
        shipped verbatim, carrying a hand-written
        'azgames.poki2.online-pwa-e5897196'. Nothing recomputed it, so editing
        src/styles/extra.css and rebuilding produced a dist whose
        css/style.css had changed while the cache name had not — verified by
        appending a real rule (.az-probe-x{outline:1px solid red}), rebuilding,
        and watching the token stay identical. That is the failure the name is
        supposed to prevent: a returning visitor's worker answers cache-first
        for CSS and JS, so a new stylesheet ships under the old cache key and
        they keep the old one indefinitely, which is precisely the audience a
        service worker exists for.

        Which files: every one the worker answers cache-first, taken from the
        worker's own STATIC regex rather than from its SHELL pre-cache list.
        SHELL holds four entries and no CSS or JS at all, so a token derived
        from it would not move when the stylesheet changed — the same mistake
        fixed on the apex host. The worker file itself is excluded: it matches
        STATIC via .js and would otherwise be hashed into the very value it
        carries.
        """
        sw_path = DIST / "sw.js"
        if not sw_path.is_file():
            return
        source = sw_path.read_text(encoding="utf-8")

        static_match = re.search(r"const\s+STATIC\s*=\s*/(.+)/[a-z]*\s*;", source)
        if not static_match:
            raise SystemExit(
                "sw.js must declare a STATIC regex so the cache token can be derived"
            )
        pattern = re.compile(static_match.group(1), re.I)

        self_path = sw_path.resolve()
        files = sorted(
            (p for p in DIST.rglob("*")
             if p.is_file() and pattern.search(p.name) and p.resolve() != self_path),
            key=lambda p: p.relative_to(DIST).as_posix(),
        )
        if not files:
            raise SystemExit("sw.js STATIC matched no files; the token would be meaningless")

        digest = hashlib.sha256()
        for f in files:
            digest.update(f.relative_to(DIST).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(f.read_bytes())
            digest.update(b"\0")
        token = digest.hexdigest()[:8]

        stamped, count = re.subn(
            r"const\s+CACHE\s*=\s*'[^']*'",
            f"const CACHE = 'azgames.poki2.online-pwa-{token}'",
            source,
        )
        if count != 1:
            raise SystemExit(
                f"expected exactly one `const CACHE = '...'` in sw.js, found {count}"
            )
        sw_path.write_text(stamped, encoding="utf-8")
        print(f"stamped sw cache: azgames.poki2.online-pwa-{token} "
              f"(over {len(files)} cache-first files)")

    def run(self, keep: bool = False) -> None:
        if DIST.exists() and not keep:
            shutil.rmtree(DIST)
        DIST.mkdir(parents=True, exist_ok=True)

        self.build_home()
        for game in self.games:
            self.build_game(game)
        self.build_categories()
        self.build_all_games()
        self.build_search()
        self.build_static()
        self.build_misc()
        self.stamp_service_worker()

        # --- lastmod bookkeeping -------------------------------------------
        # Second pass over exactly the sitemap URLs, so every one of them is in
        # the store (write() already registered each; this is the authoritative
        # sweep and it also asserts the two agree).
        for path, _priority in self.written:
            if path not in self.lastmods:
                raise SystemExit(
                    f"lastmod: {path} was written but never fingerprinted — "
                    "write() and the sitemap list disagree"
                )
        self.lastmod_store.save()

        stats = self.lastmod_store.stats
        print(
            f"lastmod: {stats['kept']} kept, {stats['bumped']} bumped (content changed), "
            f"{stats['seeded']} seeded from source date, {stats['unknown']} unknown"
        )
        # A whole-site bump is almost never 314 pages changing at once: it is what
        # a shared-template edit looks like, and on 2026-12-13 it happened while
        # data/sitemap-lastmod.json was left out of the commit, so CI rebuilt from
        # the old ledger and re-dated everything again. The dates were defensible,
        # the ledger was not, and nothing said so. Flag the shape loudly; it is
        # the moment to remember that the ledger is part of the change.
        bumped, total = stats["bumped"], len(self.lastmods)
        if total and bumped >= 0.9 * total:
            print(
                f"  NOTE: {bumped}/{total} URLs were re-dated at once. If that came "
                f"from a shared template edit, commit data/sitemap-lastmod.json in "
                f"the same commit or the next CI build re-dates them again."
            )
        if self.lastmod_store.unknown:
            preview = ", ".join(self.lastmod_store.unknown[:6])
            more = len(self.lastmod_store.unknown) - 6
            print(
                f"  WARNING: {len(self.lastmod_store.unknown)} URL(s) had no provenance "
                f"and were dated today: {preview}"
                + (f" (+{more} more)" if more > 0 else "")
            )

        pages = len(list(DIST.rglob("*.html")))
        size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
        print(f"built {pages} pages, {len(list((DIST / 'img' / 'game').glob('*.webp')))} images, "
              f"{size / 1e6:.1f} MB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="do not wipe dist/ first")
    args = ap.parse_args()
    Site().run(keep=args.keep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
