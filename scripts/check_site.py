#!/usr/bin/env python3
"""Check the generated site against the receipt data and the deploy rules."""

from __future__ import annotations

import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {"content", "templates", "scripts", "data", ".git"}
SMS = (
    "No mobile information will be shared with third parties/affiliates for "
    "marketing/promotional purposes. All other categories exclude text messaging "
    "originator opt-in data and consent; this information will not be shared with "
    "any third parties."
)
ALLOWED_HOSTS = {"www.instagram.com", "x.com"}
INSTAGRAM_HANDLE = "receiptsnrecipes"
INSTAGRAM_URL = "https://www.instagram.com/receiptsnrecipes/"
X_HANDLE = "receiptsrecipes"
# Launch pages brought over from main. They use the launch stylesheet and
# do not carry diary JSON-LD. The handle check still covers them.
LAUNCH_PAGES = {
    "receipt-dinners-1/index.html",
    "receipts/2025-01-26-walmart.html",
    "receipts/index.html",
    "recipes/dumpling-and-broccoli-rice-bowl.html",
    "recipes/index.html",
}


class Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.ids: set[str] = set()
        self.h1 = 0
        self.scripts: list[tuple[dict, str]] = []
        self.stylesheets: list[str] = []
        self.metas: list[dict] = []
        self.canonical = ""
        self.current_script: dict | None = None
        self.script_buf: list[str] = []
        self.text_buf: list[str] = []
        self.anchors = 0
        self.placeholder_anchors = 0
        self.in_placeholder = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        if tag == "a":
            self.anchors += 1
            self.hrefs.append(attr.get("href", ""))
            if self.in_placeholder:
                self.placeholder_anchors += 1
        if "id" in attr and attr["id"]:
            self.ids.add(attr["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "script":
            self.current_script = attr
            self.script_buf = []
        if tag == "link" and attr.get("rel") == "stylesheet":
            self.stylesheets.append(attr.get("href", ""))
        if tag == "link" and attr.get("rel") == "canonical":
            self.canonical = attr.get("href", "")
        if tag == "meta":
            self.metas.append(attr)
        if tag == "aside" and attr.get("data-affiliate") == "placeholder":
            self.in_placeholder = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.current_script is not None:
            self.scripts.append((self.current_script, "".join(self.script_buf)))
            self.current_script = None
        if tag == "aside" and self.in_placeholder:
            self.in_placeholder = False

    def handle_data(self, data: str) -> None:
        self.text_buf.append(data)
        if self.current_script is not None:
            self.script_buf.append(data)


def fail(problems: list[str], message: str) -> None:
    problems.append(message)


def local_target(href: str) -> str | None:
    path = href.split("#", 1)[0]
    if path == "":
        return None
    if path.startswith("/"):
        relative = path.lstrip("/")
    else:
        return None
    if relative == "" or relative.endswith("/"):
        relative += "index.html"
    return relative


def main() -> int:
    problems: list[str] = []
    data = json.loads((ROOT / "data" / "receipts.json").read_text(encoding="utf-8"))
    site = data["site"]
    receipts = data["receipts"]
    cname = (ROOT / "CNAME").read_bytes()
    if cname not in (b"receiptsandrecipes.com", b"receiptsandrecipes.com\n"):
        fail(problems, f"CNAME is {cname!r}")
    if not (ROOT / ".nojekyll").is_file():
        fail(problems, "missing .nojekyll")
    if site["instagramHandle"] == "receiptsrecipes":
        fail(problems, "found the old Instagram handle @receiptsrecipes")
    elif site["instagramHandle"] != INSTAGRAM_HANDLE:
        fail(problems, "instagram handle must be @receiptsnrecipes")
    if site["xHandle"] != X_HANDLE:
        fail(problems, "x handle drifted from @receiptsrecipes")

    pages: dict[str, Parser] = {}
    html_files = [
        path
        for path in ROOT.rglob("*.html")
        if not (set(path.relative_to(ROOT).parts) & SKIP_PARTS)
    ]
    if not html_files:
        fail(problems, "no generated html")
    for path in html_files:
        parser = Parser()
        text = path.read_text(encoding="utf-8")
        parser.feed(text)
        pages[str(path.relative_to(ROOT))] = parser
        if parser.h1 != 1:
            fail(problems, f"{path.name} has {parser.h1} h1 elements ({path})")
        if 'href="#content"' not in text:
            fail(problems, f"{path} missing skip link")
        if 'name="viewport"' not in text:
            fail(problems, f"{path} missing viewport")
        relative = str(path.relative_to(ROOT))
        launch = relative in LAUNCH_PAGES
        if "application/ld+json" not in text and not launch:
            fail(problems, f"{path} missing json-ld")
        external_scripts = [attr for attr, _ in parser.scripts if attr.get("src")]
        if external_scripts:
            fail(problems, f"{path} loads an external script")
        expected_sheet = "/css/site.css" if launch else "/assets/site.css"
        if parser.stylesheets != [expected_sheet]:
            fail(problems, f"{path} uses stylesheet {parser.stylesheets}")
        if not launch and INSTAGRAM_URL not in text:
            fail(problems, f"{relative} missing Instagram link {INSTAGRAM_URL}")
        for attr, body in parser.scripts:
            if attr.get("type") == "application/ld+json":
                try:
                    json.loads(body)
                except json.JSONDecodeError as error:
                    fail(problems, f"{path} has broken json-ld ({error})")

    required = [
        "index.html",
        "about.html",
        "offerings.html",
        "contact.html",
        "disclosure.html",
        "privacy.html",
        "terms.html",
        "404.html",
        "archive/index.html",
        "feed.xml",
        "sitemap.xml",
        "robots.txt",
        "assets/site.css",
        "assets/favicon.svg",
        "assets/og.png",
        "receipt-dinners-1/index.html",
        "assets/receipt-dinners-1/receipt-2026-11-22-hmart-redacted.png",
        "assets/receipts/2025-01-26-walmart.webp",
        "css/site.css",
        "favicon.ico",
        "favicon.svg",
        "receipts/index.html",
        "receipts/2025-01-26-walmart.html",
        "recipes/index.html",
        "recipes/dumpling-and-broccoli-rice-bowl.html",
    ]
    for receipt in receipts:
        required.append(f"receipts/{receipt['id']}/index.html")
        year, month, _day = receipt["receiptDate"].split("-")
        required.append(f"archive/{year}/{month}/index.html")
        store_slug = re.sub(r"[^a-z0-9]+", "-", receipt["store"].lower()).strip("-")
        required.append(f"archive/store/{store_slug}/index.html")
    for relative in required:
        if not (ROOT / relative).is_file():
            fail(problems, f"missing {relative}")

    # Link check across generated pages.
    for relative, parser in pages.items():
        for href in parser.hrefs:
            if href.startswith("mailto:"):
                if site["email"] not in href:
                    fail(problems, f"{relative} mailto is not the site email: {href}")
                continue
            if href.startswith("#"):
                fragment = href[1:]
                if fragment and fragment not in parser.ids:
                    fail(problems, f"{relative} missing id {fragment}")
                continue
            if href.startswith("http://") or href.startswith("https://"):
                host = href.split("/")[2]
                if host not in ALLOWED_HOSTS:
                    fail(problems, f"{relative} links off-site to {href}")
                continue
            if href.startswith("javascript:"):
                fail(problems, f"{relative} has javascript href")
                continue
            target = local_target(href)
            if target is None:
                fail(problems, f"{relative} has unusual href {href}")
                continue
            if not (ROOT / target).is_file():
                fail(problems, f"{relative} -> {href} ({target} missing)")
            fragment = href.split("#", 1)[1] if "#" in href else ""
            if fragment:
                target_parser = pages.get(target)
                if target_parser is None:
                    other = Parser()
                    other.feed((ROOT / target).read_text(encoding="utf-8"))
                    pages[target] = other
                    target_parser = other
                if fragment not in target_parser.ids:
                    fail(problems, f"{relative} fragment #{fragment} missing on {target}")

    blob = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in html_files)
    for name in ("Wren", "Gio", "Teo"):
        if re.search(rf"\b{name}\b", blob, re.I):
            fail(problems, f"found disallowed name {name}")
    if re.search(r"tiktok|facebook", blob, re.I):
        fail(problems, "found a social target that should not be on the site")
    # X still uses @receiptsrecipes. Everywhere else, that string is the old
    # Instagram handle and must not appear.
    x_profile = re.compile(
        r'<a\b[^>]*href="https://x\.com/receiptsrecipes"[^>]*>.*?</a>',
        re.I | re.S,
    )
    scrubbed = x_profile.sub("", blob).replace("https://x.com/receiptsrecipes", "")
    if re.search(r"receiptsrecipes", scrubbed, re.I):
        fail(problems, "found the old Instagram handle @receiptsrecipes")
    for url in re.findall(r"https://www\.instagram\.com/[A-Za-z0-9._]+/?", blob):
        normalized = url if url.endswith("/") else url + "/"
        if normalized.lower() != INSTAGRAM_URL:
            fail(
                problems,
                f"instagram link {url} is not {INSTAGRAM_URL}",
            )
    diary = receipts[0]["diary"]
    home = (ROOT / "index.html").read_text(encoding="utf-8")
    entry = (ROOT / "receipts" / receipts[0]["id"] / "index.html").read_text(encoding="utf-8")
    if html.escape(diary, quote=True) not in home or html.escape(diary, quote=True) not in entry:
        fail(problems, "diary sentence missing from home or the receipt page")
    if html.escape(site["welcome"], quote=True) not in home:
        fail(problems, "welcome sentence missing from home")
    privacy = (ROOT / "privacy.html").read_text(encoding="utf-8")
    if SMS not in privacy:
        fail(problems, "privacy policy lost the SMS sentence")
    terms = (ROOT / "terms.html").read_text(encoding="utf-8")
    if "Reply <strong>STOP</strong> to opt out at any time." not in terms:
        fail(problems, "SMS terms lost the STOP line")
    if 'data-affiliate="live"' in blob:
        fail(problems, "a live affiliate link was emitted")
    if 'rel="sponsored"' in blob:
        fail(problems, "a sponsored affiliate href was emitted")
    if "Not live." not in entry:
        fail(problems, "receipt page is missing the not-live placeholder")
    entry_parser = pages[f"receipts/{receipts[0]['id']}/index.html"]
    types = []
    for attr, body in entry_parser.scripts:
        if attr.get("type") == "application/ld+json":
            types.extend(
                node.get("@type")
                for node in json.loads(body).get("@graph", [])
                if isinstance(node, dict)
            )
    for needed in ("Article", "Recipe", "BreadcrumbList"):
        if needed not in types:
            fail(problems, f"receipt schema missing {needed}")

    sitemap = ElementTree.parse(ROOT / "sitemap.xml")
    locs = [node.text or "" for node in sitemap.iter() if node.tag.endswith("loc")]
    receipt_url = f"{site['url'].rstrip('/')}/receipts/{receipts[0]['id']}/"
    if receipt_url not in locs:
        fail(problems, "sitemap missing the receipt url")
    if f"{site['url'].rstrip('/')}/disclosure.html" not in locs:
        fail(problems, "sitemap missing disclosure")
    feed = ElementTree.parse(ROOT / "feed.xml")
    guids = [node.text or "" for node in feed.iter() if node.tag == "guid"]
    if receipt_url not in guids:
        fail(problems, "rss missing the receipt guid")
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    if f"Sitemap: {site['url'].rstrip('/')}/sitemap.xml" not in robots:
        fail(problems, "robots.txt missing sitemap")

    for relative, parser in pages.items():
        descriptions = [meta.get("content", "") for meta in parser.metas if meta.get("name") == "description"]
        if not descriptions or not descriptions[0].strip():
            fail(problems, f"{relative} missing meta description")
        if not parser.canonical.startswith(site["url"]):
            fail(problems, f"{relative} canonical is {parser.canonical!r}")

    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    print(f"ok: {len(pages)} html pages, {len(locs)} sitemap urls, {len(receipts)} receipt(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
