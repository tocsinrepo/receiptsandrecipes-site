#!/usr/bin/env python3
"""Build the static Receipts & Recipes site from data/receipts.json.

Edit data/receipts.json (and the fragments in content/ for the standing
pages). Then, from the repo root:

    python3 scripts/build.py
    python3 scripts/check_site.py

GitHub Pages serves the generated HTML. This script does not call the
network and does not change CNAME.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "receipts.json"
LAYOUT = ROOT / "templates" / "layout.html"

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

ICON_IG = (
    '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" '
    'fill="none" stroke="currentColor" stroke-width="1.7">'
    '<rect x="4" y="4" width="16" height="16" rx="4"/>'
    '<circle cx="12" cy="12" r="3.5"/>'
    '<circle cx="17.3" cy="6.8" r="0.8" fill="currentColor" stroke="none"/>'
    "</svg>"
)
ICON_X = (
    '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" '
    'fill="none" stroke="currentColor" stroke-width="1.8">'
    '<path d="M5 5l14 14M19 5L5 19"/>'
    "</svg>"
)


def die(message: str) -> None:
    raise SystemExit(f"build: {message}")


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def load() -> dict:
    try:
        data = json.loads(DATA.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        die(f"data/receipts.json is not valid JSON ({error})")
    validate(data)
    data["receipts"] = sorted(
        data["receipts"],
        key=lambda receipt: (receipt["receiptDate"], receipt["published"], receipt["id"]),
        reverse=True,
    )
    return data


def validate(data: dict) -> None:
    site = data.get("site")
    if not isinstance(site, dict):
        die("site object missing")
    required = (
        "name",
        "tagline",
        "welcome",
        "url",
        "email",
        "publisher",
        "locality",
        "region",
        "instagramHandle",
        "xHandle",
        "copyrightYear",
        "pagesLastmod",
        "privacyEffective",
    )
    for key in required:
        if not str(site.get(key, "")).strip():
            die(f"site.{key} is empty")
    if site["url"].rstrip("/") != "https://receiptsandrecipes.com":
        die("site.url must stay https://receiptsandrecipes.com")
    parse_date(site["pagesLastmod"], "site.pagesLastmod")
    if site["email"].count("@") != 1:
        die("site.email is not an email address")
    if not re.fullmatch(r"[A-Za-z0-9._]{2,30}", site["instagramHandle"]):
        die("instagram handle has unexpected characters")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,30}", site["xHandle"]):
        die("x handle has unexpected characters")
    receipts = data.get("receipts")
    if not isinstance(receipts, list):
        die("receipts must be a list")
    seen: set[str] = set()
    for receipt in receipts:
        ident = receipt.get("id", "?")
        for key in (
            "id",
            "title",
            "receiptDate",
            "published",
            "store",
            "total",
            "currency",
            "diary",
            "items",
        ):
            if receipt.get(key) in (None, "", []):
                die(f"{ident} is missing {key}")
        if not ID_RE.fullmatch(receipt["id"]):
            die(f"id {receipt['id']!r} must be lowercase words separated by hyphens")
        if receipt["id"] in seen:
            die(f"duplicate id {receipt['id']}")
        seen.add(receipt["id"])
        receipt_day = parse_date(receipt["receiptDate"], ident)
        published = parse_date(receipt["published"], ident)
        modified = parse_date(receipt.get("modified") or receipt["published"], ident)
        if published < receipt_day:
            die(f"{ident} is marked published before the receipt date")
        if modified < published:
            die(f"{ident} is marked modified before it was published")
        if receipt["currency"] != "USD":
            die(f"{ident} uses {receipt['currency']}. Add a currency symbol only when a real receipt needs it.")
        if not re.fullmatch(r"\d+\.\d{2}", receipt["total"]):
            die(f"{ident} total must look like 75.29")
        if f"${receipt['total']}" not in receipt["diary"]:
            die(f"{ident} diary text does not include ${receipt['total']}")
        if receipt["store"] not in receipt["diary"]:
            die(f"{ident} diary text does not name the store")
        for item in receipt["items"]:
            if not isinstance(item, str) or not item.strip():
                die(f"{ident} has a blank item")
            if item not in receipt["diary"]:
                die(f"{ident} lists {item!r} but that text is not in the diary sentence")
        recipe = receipt.get("recipe")
        if recipe:
            if recipe.get("kitchenTested") is False and "Not yet kitchen-tested" not in recipe.get("label", ""):
                die(f"{ident} recipe is not kitchen-tested and must say so")
            if recipe.get("kitchenTested") is True and "Not yet kitchen-tested" in recipe.get("label", ""):
                die(f"{ident} recipe is marked tested and untested at the same time")
            if not recipe.get("name") or not recipe.get("ingredients") or not recipe.get("steps"):
                die(f"{ident} recipe needs a name, ingredients, and steps")
            for ingredient in recipe["ingredients"]:
                if ingredient not in recipe.get("haulLine", ""):
                    die(f"{ident} ingredient {ingredient!r} is not in the haul line")
            if f"Serves {recipe.get('serves')}" not in recipe.get("haulLine", ""):
                die(f"{ident} haul line must include the serves count")
        for slot in receipt.get("affiliateSlots") or []:
            status = slot.get("status")
            if status not in ("not-live", "live"):
                die(f"{ident} affiliate slot {slot.get('id')} has status {status!r}")
            href = slot.get("href")
            if status == "not-live" and href:
                die(f"{ident} placeholder slot {slot.get('id')} must not have an href")
            if status == "live":
                if not isinstance(href, str) or not href.startswith("https://"):
                    die(f"{ident} live affiliate slot needs an https href")
                if "affiliate" not in slot.get("label", "").lower():
                    die(f"{ident} live affiliate slot label must say affiliate")


def parse_date(value: str, label: str):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        die(f"{label} has a bad date {value!r}")


def long_date(iso: str) -> str:
    day = datetime.strptime(iso, "%Y-%m-%d")
    return f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


def rfc822(iso: str) -> str:
    day = datetime.strptime(iso, "%Y-%m-%d")
    return day.strftime("%a, %d %b %Y 00:00:00 GMT")


def money(receipt: dict) -> str:
    return f"${receipt['total']}"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not slug:
        die(f"could not make a slug from {value!r}")
    return slug


def receipt_href(receipt: dict) -> str:
    return f"/receipts/{receipt['id']}/"


def month_key(receipt: dict) -> str:
    return receipt["receiptDate"][:7]


def month_label(key: str) -> str:
    year, month = key.split("-")
    return f"{MONTHS[int(month) - 1]} {year}"


def month_href(key: str) -> str:
    year, month = key.split("-")
    return f"/archive/{year}/{month}/"


def store_href(store: str) -> str:
    return f"/archive/store/{slugify(store)}/"


def absolute(site: dict, path: str) -> str:
    if path == "/":
        return site["url"].rstrip("/") + "/"
    return site["url"].rstrip("/") + path


def instagram_url(site: dict) -> str:
    return f"https://www.instagram.com/{site['instagramHandle']}/"


def x_url(site: dict) -> str:
    return f"https://x.com/{site['xHandle']}"


def social_items(site: dict, compact: bool = False) -> str:
    ig = instagram_url(site)
    xlink = x_url(site)
    handle_ig = esc(site["instagramHandle"])
    handle_x = esc(site["xHandle"])
    ig_handle = f'<span class="sr-only">@{handle_ig}</span>' if compact else f' <span class="at">@{handle_ig}</span>'
    x_handle = f'<span class="sr-only">@{handle_x}</span>' if compact else f' <span class="at">@{handle_x}</span>'
    return (
        f'<li><a href="{ig}" rel="me noopener noreferrer" target="_blank">'
        f"{ICON_IG}Instagram{ig_handle}"
        f'<span class="sr-only"> (opens in a new tab)</span></a></li>'
        f'<li><a href="{xlink}" rel="me noopener noreferrer" target="_blank">'
        f"{ICON_X}X{x_handle}"
        f'<span class="sr-only"> (opens in a new tab)</span></a></li>'
    )


def header(site: dict, current: str | None) -> str:
    items = [
        ("/", "Home", "home"),
        ("/about.html", "About", "about"),
        ("/offerings.html", "Offerings", "offerings"),
        ("/archive/", "Archive", "archive"),
        ("/contact.html", "Contact", "contact"),
    ]
    links = []
    for href, label, key in items:
        current_attr = ' aria-current="page"' if key == current else ""
        links.append(f'<li><a href="{href}"{current_attr}>{label}</a></li>')
    name = esc(site["name"])
    tagline = esc(site["tagline"])
    return f"""<header class="site-header">
<div class="wrap-wide header-inner">
<div class="header-top">
<a class="brand" href="/">
<span class="brand-name">{name}</span>
<span class="brand-tag">{tagline}</span>
</a>
<ul class="social social-header" aria-label="Social">
{social_items(site, compact=True)}
</ul>
</div>
<nav class="site-nav" aria-label="Primary">
<ul>
{''.join(links)}
</ul>
</nav>
</div>
</header>"""


def footer(site: dict) -> str:
    name = esc(site["name"])
    tagline = esc(site["tagline"])
    place = esc(f"{site['publisher']}, {site['locality']}, {site['region']}")
    email = esc(site["email"])
    year = esc(site["copyrightYear"])
    return f"""<footer class="site-footer">
<div class="wrap-wide footer-grid">
<div class="footer-brand">
<a class="footer-name" href="/">{name}</a>
<p>{tagline}</p>
<p>{place}</p>
</div>
<nav aria-label="Explore">
<h2>Explore</h2>
<ul>
<li><a href="/">Home</a></li>
<li><a href="/about.html">About</a></li>
<li><a href="/offerings.html">Offerings</a></li>
<li><a href="/archive/">Archive</a></li>
<li><a href="/contact.html">Contact</a></li>
</ul>
</nav>
<nav aria-label="Policies">
<h2>Policies</h2>
<ul>
<li><a href="/privacy.html">Privacy Policy</a></li>
<li><a href="/terms.html">SMS Terms</a></li>
<li><a href="/disclosure.html">Affiliate disclosure</a></li>
<li><a href="/sitemap.xml">Sitemap</a></li>
<li><a href="/feed.xml">RSS</a></li>
<li><a href="mailto:{email}">{email}</a></li>
</ul>
<h2>Social</h2>
<ul class="social">
{social_items(site)}
</ul>
</nav>
</div>
<div class="wrap-wide">
<p class="copy">&copy; {year} {place}</p>
</div>
</footer>"""


def crumbs(parts: list[tuple[str | None, str]]) -> str:
    items = []
    for href, label in parts:
        safe = esc(label)
        if href is None:
            items.append(f'<li aria-current="page">{safe}</li>')
        else:
            items.append(f'<li><a href="{href}">{safe}</a></li>')
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{"".join(items)}</ol></nav>'


def render_slot(slot: dict) -> str:
    label = esc(slot["label"])
    note = esc(slot["note"])
    disclosure = '<p><a href="/disclosure.html">Affiliate disclosure</a></p>'
    if slot["status"] == "live":
        href = esc(slot["href"])
        return f"""<aside class="affiliate-slot" data-affiliate="live">
<p class="affiliate-kicker">Affiliate link</p>
<p><a href="{href}" rel="sponsored noopener noreferrer" target="_blank">{label}<span class="sr-only"> (opens in a new tab)</span></a></p>
<p>{note}</p>
{disclosure}
</aside>"""
    return f"""<aside class="affiliate-slot" data-affiliate="placeholder" role="note">
<p class="affiliate-kicker">{label}</p>
<p>{note}</p>
{disclosure}
</aside>"""


def render_slip(receipt: dict, with_heading: bool) -> str:
    items = "".join(f"<li>{esc(item)}</li>" for item in receipt["items"])
    heading = "<h2>Receipt</h2>" if with_heading else ""
    count = len(receipt["items"])
    noun = "item" if count == 1 else "items"
    when = esc(long_date(receipt["receiptDate"]))
    return f"""<section class="slip" aria-label="Grocery receipt">
{heading}
<p class="slip-store">{esc(receipt["store"])}</p>
<p class="slip-date"><time datetime="{receipt["receiptDate"]}">{when}</time> · {count} {noun}</p>
<ul>
{items}
</ul>
<p class="slip-total"><span>Order total</span><span>{esc(money(receipt))}</span></p>
<p class="slip-note">The published note gives the order total and these item names. It does not give a price for each item.</p>
</section>"""


def render_recipe(recipe: dict) -> str:
    ingredients = "".join(f"<li>{esc(item)}</li>" for item in recipe["ingredients"])
    steps = "".join(f"<li>{esc(step)}</li>" for step in recipe["steps"])
    return f"""<section id="recipe" aria-labelledby="recipe-title">
<h2 id="recipe-title">Recipe teaser: {esc(recipe["name"])}</h2>
<p class="badge">{esc(recipe["label"])}</p>
<p>{esc(recipe["haulLine"])}</p>
<h3>Ingredients</h3>
<ul>
{ingredients}
</ul>
<h3>Steps</h3>
<ol class="steps">
{steps}
</ol>
</section>"""


def entry_card(receipt: dict) -> str:
    href = receipt_href(receipt)
    recipe = ""
    if receipt.get("recipe"):
        recipe = (
            f'<p>{esc(receipt["recipe"]["label"])} '
            f'<a href="{href}#recipe">{esc(receipt["recipe"]["name"])}</a></p>'
        )
    return f"""<article class="entry-card">
<p class="kicker">{esc(long_date(receipt["receiptDate"]))} · {esc(receipt["store"])}</p>
<p class="entry-title"><a href="{href}">{esc(receipt["title"])}</a></p>
<p>Order total {esc(money(receipt))} · Published <time datetime="{receipt["published"]}">{esc(long_date(receipt["published"]))}</time></p>
<p>{esc(receipt["diary"])}</p>
{recipe}
</article>"""


def home_main(site: dict, receipts: list[dict]) -> str:
    if receipts:
        receipt = receipts[0]
        href = receipt_href(receipt)
        recipe_bit = ""
        if receipt.get("recipe"):
            recipe_bit = f"""<h2>Recipe teaser</h2>
<p class="badge">{esc(receipt["recipe"]["label"])}</p>
<p>{esc(receipt["recipe"]["haulLine"])}</p>
<p><a href="{href}#recipe">Read the steps for {esc(receipt["recipe"]["name"])}</a></p>"""
        feature = f"""<h2>From the receipt diary</h2>
<p class="kicker">Published <time datetime="{receipt["published"]}">{esc(long_date(receipt["published"]))}</time></p>
<h3><a href="{href}">{esc(receipt["title"])}</a></h3>
<p>{esc(receipt["diary"])}</p>
{render_slip(receipt, False)}
<p><a href="{href}">Permanent page for this receipt</a></p>
{recipe_bit}"""
    else:
        feature = """<h2>From the receipt diary</h2>
<p>No receipt post is published yet. The archive is ready for the next real receipt.</p>"""
    return f"""<h1>{esc(site["name"])}</h1>
<p class="dek">{esc(site["tagline"])}</p>
<p>{esc(site["welcome"])}</p>
{feature}
<h2>What a cart can become</h2>
<ol class="offer-list">
<li><h3>Receipt-diary posts</h3><p>A real cart, written down: date, store, total, and the items on that receipt.</p></li>
<li><h3>Everyday recipes</h3><p>Simple meals drawn from a grocery haul, marked when they are still a teaser.</p></li>
<li><h3>Budget meal ideas</h3><p>Dinner ideas that start from groceries already bought, with the receipt total left in view.</p></li>
</ol>
<p><a href="/offerings.html">See what this site offers</a> · <a href="/archive/">Browse the archive</a> · <a href="/about.html">Read the method</a></p>"""


def offerings_main(receipts: list[dict]) -> str:
    count = len(receipts)
    if count == 0:
        count_sentence = "None are published yet."
    elif count == 1:
        count_sentence = "One post is on the record so far."
    else:
        count_sentence = f"{count} posts are on the record."
    cards = []
    for receipt in receipts:
        recipe = receipt.get("recipe")
        if not recipe:
            continue
        href = receipt_href(receipt)
        cards.append(
            f"""<article class="entry-card">
<h3><a href="{href}#recipe">{esc(recipe["name"])}</a></h3>
<p class="badge">{esc(recipe["label"])}</p>
<p>{esc(recipe["haulLine"])}</p>
<p>Published with <a href="{href}">{esc(receipt["title"])}</a>.</p>
</article>"""
        )
    recipe_html = "".join(cards) if cards else "<p>No recipe has been published with a receipt yet.</p>"
    return f"""<h1>Offerings</h1>
<p class="dek">Receipt-diary posts, everyday recipes, and budget meal ideas. Each one starts with a grocery receipt.</p>
<h2>Receipt-diary posts</h2>
<p>A diary post is a real cart on the record: the date, the store, the order total, and the items from that receipt. {count_sentence}</p>
<p><a href="/archive/">Browse the archive</a></p>
<h2>Everyday recipes</h2>
<p>When a trip suggests a meal, the post can include a recipe. A recipe that has not been kitchen-tested is marked as a teaser.</p>
{recipe_html}
<h2>Budget meal ideas</h2>
<p>Budget meal ideas here are ordinary dinners and pairings tied to a real cart. The receipt total stays on the page, so the idea stays attached to a trip that already happened.</p>
<h2>A content site</h2>
<p>We do not sell products on this site. Spots marked as affiliate link placeholders are not live. Read the <a href="/disclosure.html">affiliate disclosure</a>.</p>"""


def archive_main(receipts: list[dict]) -> str:
    intro = """<h1>Archive</h1>
<p class="dek">Every receipt post on this site. Months follow the date on the receipt. Stores follow the name on the receipt.</p>"""
    if not receipts:
        return intro + "<p>No receipt post is published yet.</p>"
    by_month: dict[str, list[dict]] = {}
    by_store: dict[str, list[dict]] = {}
    for receipt in receipts:
        by_month.setdefault(month_key(receipt), []).append(receipt)
        by_store.setdefault(receipt["store"], []).append(receipt)
    month_links = []
    month_sections = []
    for key in sorted(by_month, reverse=True):
        label = month_label(key)
        month_links.append(f'<li><a href="#m-{key}">{esc(label)}</a></li>')
        cards = "".join(entry_card(item) for item in by_month[key])
        month_sections.append(
            f"""<section id="m-{key}" aria-labelledby="h-{key}">
<h3 id="h-{key}"><a href="{month_href(key)}">{esc(label)}</a></h3>
{cards}
</section>"""
        )
    store_links = []
    store_sections = []
    for store in sorted(by_store, key=str.lower):
        slug = slugify(store)
        store_links.append(f'<li><a href="#store-{slug}">{esc(store)}</a></li>')
        cards = "".join(entry_card(item) for item in by_store[store])
        store_sections.append(
            f"""<section id="store-{slug}" aria-labelledby="h-store-{slug}">
<h3 id="h-store-{slug}"><a href="{store_href(store)}">{esc(store)}</a></h3>
{cards}
</section>"""
        )
    return (
        intro
        + "<h2>By month</h2><ul class=\"group-jump\">"
        + "".join(month_links)
        + "</ul>"
        + "".join(month_sections)
        + "<h2>By store</h2><ul class=\"group-jump\">"
        + "".join(store_links)
        + "</ul>"
        + "".join(store_sections)
    )


def group_main(title: str, dek: str, trail: list[tuple[str | None, str]], receipts: list[dict]) -> str:
    cards = "".join(entry_card(item) for item in receipts) or "<p>No receipt posts in this group.</p>"
    return f"""{crumbs(trail)}
<h1>{esc(title)}</h1>
<p class="dek">{esc(dek)}</p>
{cards}
<p><a href="/archive/">Full archive</a></p>"""


def receipt_main(receipt: dict) -> str:
    trail = crumbs(
        [
            ("/", "Home"),
            ("/archive/", "Archive"),
            (month_href(month_key(receipt)), month_label(month_key(receipt))),
            (None, receipt["title"]),
        ]
    )
    slots = receipt.get("affiliateSlots") or []
    placed = {"after-items", "after-recipe"}
    after_items = "".join(render_slot(slot) for slot in slots if slot.get("id") == "after-items")
    after_recipe = "".join(render_slot(slot) for slot in slots if slot.get("id") == "after-recipe")
    rest = "".join(render_slot(slot) for slot in slots if slot.get("id") not in placed)
    if not slots:
        rest = render_slot(
            {
                "status": "not-live",
                "label": "Affiliate link placeholder",
                "note": "Not live. No merchant link is attached to this post.",
            }
        )
    recipe = (
        render_recipe(receipt["recipe"])
        if receipt.get("recipe")
        else "<p>No recipe was published with this receipt.</p>"
    )
    return f"""{trail}
<p class="kicker">Receipt diary</p>
<h1>{esc(receipt["title"])}</h1>
<p class="meta-row">
<span>Published <time datetime="{receipt["published"]}">{esc(long_date(receipt["published"]))}</time></span>
<span>Receipt date <time datetime="{receipt["receiptDate"]}">{esc(long_date(receipt["receiptDate"]))}</time></span>
<span>Store <strong>{esc(receipt["store"])}</strong></span>
</p>
<p>{esc(receipt["diary"])}</p>
{render_slip(receipt, True)}
{after_items}
{recipe}
{after_recipe}
{rest}
<p><a href="/archive/">Back to the archive</a></p>"""


def organization(site: dict) -> dict:
    return {
        "@type": "Organization",
        "@id": site["url"].rstrip("/") + "/#tocsin",
        "name": site["publisher"],
        "email": site["email"],
        "url": site["url"].rstrip("/") + "/",
        "sameAs": [instagram_url(site), x_url(site)],
        "address": {
            "@type": "PostalAddress",
            "addressLocality": site["locality"],
            "addressRegion": site["region"],
            "addressCountry": "US",
        },
    }


def json_ld(site: dict, title: str, description: str, path: str, extra: list[dict] | None = None) -> str:
    url = absolute(site, path)
    graph: list[dict] = [
        {
            "@type": "WebSite",
            "@id": site["url"].rstrip("/") + "/#website",
            "name": site["name"],
            "url": site["url"].rstrip("/") + "/",
            "description": site["tagline"],
            "publisher": {"@id": site["url"].rstrip("/") + "/#tocsin"},
            "inLanguage": "en",
        },
        organization(site),
        {
            "@type": "WebPage",
            "@id": url + "#webpage",
            "url": url,
            "name": title,
            "description": description,
            "isPartOf": {"@id": site["url"].rstrip("/") + "/#website"},
            "inLanguage": "en",
            "publisher": {"@id": site["url"].rstrip("/") + "/#tocsin"},
        },
    ]
    if extra:
        graph.extend(extra)
    payload = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=2)
    payload = payload.replace("<", "\\u003c")
    return f'<script type="application/ld+json">\n{payload}\n</script>'


def receipt_extra(site: dict, receipt: dict) -> list[dict]:
    url = absolute(site, receipt_href(receipt))
    publisher = {"@id": site["url"].rstrip("/") + "/#tocsin"}
    graph = [
        {
            "@type": "Article",
            "@id": url + "#article",
            "headline": receipt["title"],
            "description": receipt["diary"],
            "datePublished": receipt["published"],
            "dateModified": receipt.get("modified") or receipt["published"],
            "author": publisher,
            "publisher": publisher,
            "mainEntityOfPage": url,
            "inLanguage": "en",
            "isAccessibleForFree": True,
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": absolute(site, "/")},
                {"@type": "ListItem", "position": 2, "name": "Archive", "item": absolute(site, "/archive/")},
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": month_label(month_key(receipt)),
                    "item": absolute(site, month_href(month_key(receipt))),
                },
                {"@type": "ListItem", "position": 4, "name": receipt["title"], "item": url},
            ],
        },
    ]
    recipe = receipt.get("recipe")
    if recipe:
        graph[0]["about"] = {"@id": url + "#recipe"}
        graph.append(
            {
                "@type": "Recipe",
                "@id": url + "#recipe",
                "name": recipe["name"],
                "description": f"{recipe['label']} {recipe['haulLine']}",
                "recipeYield": f"{recipe['serves']} servings",
                "recipeIngredient": recipe["ingredients"],
                "recipeInstructions": [
                    {"@type": "HowToStep", "position": index, "text": step}
                    for index, step in enumerate(recipe["steps"], start=1)
                ],
                "author": publisher,
                "datePublished": receipt["published"],
                "mainEntityOfPage": url,
            }
        )
    return graph


def render_document(
    site: dict,
    path: str,
    title: str,
    description: str,
    main: str,
    current: str | None,
    robots: str = "index, follow",
    og_type: str = "website",
    extra_head: str = "",
) -> str:
    document_title = title if title == site["name"] else f"{title} – {site['name']}"
    layout = LAYOUT.read_text(encoding="utf-8")
    tokens = {
        "TITLE": esc(document_title),
        "DESCRIPTION": esc(description),
        "PUBLISHER": esc(site["publisher"]),
        "CANONICAL": esc(absolute(site, path)),
        "SITE_NAME": esc(site["name"]),
        "OG_TITLE": esc(document_title),
        "OG_TYPE": esc(og_type),
        "OG_IMAGE": esc(absolute(site, "/assets/og.png")),
        "OG_ALT": esc(f"{site['name']}. {site['tagline']}"),
        "ROBOTS": esc(robots),
        "EXTRA_HEAD": extra_head,
        "HEADER": header(site, current),
        "MAIN": main,
        "FOOTER": footer(site),
    }
    for key, value in tokens.items():
        layout = layout.replace(f"@@{key}@@", value)
    if "@@" in layout:
        die(f"unfilled template token while building {path}")
    return layout if layout.endswith("\n") else layout + "\n"


def write(relative: str, text: str) -> None:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read_fragment(name: str) -> str:
    path = ROOT / "content" / name
    if not path.is_file():
        die(f"missing content/{name}")
    return path.read_text(encoding="utf-8").strip()


def build_sitemap(site: dict, rows: list[tuple[str, str]]) -> str:
    body = []
    for path, lastmod in rows:
        body.append(
            "  <url>\n"
            f"    <loc>{esc(absolute(site, path))}</loc>\n"
            f"    <lastmod>{esc(lastmod)}</lastmod>\n"
            "  </url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(body)
        + "\n</urlset>\n"
    )


def build_feed(site: dict, receipts: list[dict]) -> str:
    newest = max((item["published"] for item in receipts), default=site["pagesLastmod"])
    items = []
    for receipt in sorted(receipts, key=lambda item: item["published"], reverse=True):
        link = absolute(site, receipt_href(receipt))
        items.append(
            "    <item>\n"
            f"      <title>{esc(receipt['title'])}</title>\n"
            f"      <link>{esc(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{esc(link)}</guid>\n"
            f"      <pubDate>{rfc822(receipt['published'])}</pubDate>\n"
            f"      <description>{esc(receipt['diary'])}</description>\n"
            "    </item>"
        )
    email = esc(site["email"])
    publisher = esc(site["publisher"])
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        f"    <title>{esc(site['name'])}</title>\n"
        f"    <link>{esc(absolute(site, '/'))}</link>\n"
        f"    <description>{esc(site['tagline'])}</description>\n"
        "    <language>en-us</language>\n"
        f"    <copyright>{esc(site['copyrightYear'])} {publisher}</copyright>\n"
        f"    <managingEditor>{email} ({publisher})</managingEditor>\n"
        f"    <lastBuildDate>{rfc822(newest)}</lastBuildDate>\n"
        + ("\n".join(items) + "\n" if items else "")
        + "  </channel>\n</rss>\n"
    )


def build_robots(site: dict) -> str:
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /content/\n"
        "Disallow: /templates/\n"
        "Disallow: /scripts/\n"
        "Disallow: /data/\n"
        "\n"
        f"Sitemap: {site['url'].rstrip('/')}/sitemap.xml\n"
    )


def main() -> None:
    data = load()
    site = data["site"]
    receipts = data["receipts"]
    archive = ROOT / "archive"
    if archive.exists():
        shutil.rmtree(archive)
    # Diary posts live in receipts/<id>/index.html. Flat files in receipts/
    # are launch-site pages from main (receipts/index.html and
    # receipts/<id>.html) and must survive a rebuild.
    receipts_dir = ROOT / "receipts"
    if receipts_dir.exists():
        for child in receipts_dir.iterdir():
            if child.is_dir():
                shutil.rmtree(child)

    pages: list[tuple[str, str]] = []

    def add(path: str, lastmod: str, document: str) -> None:
        relative = "index.html" if path == "/" else path.strip("/") + ("/index.html" if path.endswith("/") else "")
        write(relative, document)
        pages.append((path, lastmod))

    home_description = "Everyday food ideas that start with a grocery receipt. A Tocsin LLC project."
    add(
        "/",
        site["pagesLastmod"],
        render_document(
            site,
            "/",
            site["name"],
            home_description,
            home_main(site, receipts),
            "home",
            extra_head=json_ld(site, site["name"], home_description, "/"),
        ),
    )

    static_pages = [
        (
            "/about.html",
            "about",
            "About",
            "How Receipts & Recipes turns a real grocery receipt into a diary post and a recipe idea.",
            read_fragment("about.html"),
        ),
        (
            "/offerings.html",
            "offerings",
            "Offerings",
            "Receipt-diary posts, everyday recipes, and budget meal ideas from real grocery carts.",
            offerings_main(receipts),
        ),
        (
            "/contact.html",
            "contact",
            "Contact",
            "Email Tocsin LLC about Receipts & Recipes.",
            read_fragment("contact.html"),
        ),
        (
            "/disclosure.html",
            None,
            "Affiliate disclosure",
            "Affiliate disclosure for Receipts & Recipes. Placeholder links are not live.",
            read_fragment("disclosure.html"),
        ),
        (
            "/privacy.html",
            None,
            "Privacy Policy",
            f"Privacy policy for Receipts & Recipes, a Tocsin LLC food content site. Effective {site['privacyEffective']}.",
            "<h1>Privacy Policy</h1>\n"
            f"<p>Effective date: {esc(site['privacyEffective'])}</p>\n"
            + read_fragment("privacy-body.html"),
        ),
        (
            "/terms.html",
            None,
            "SMS Terms",
            "SMS terms for Receipts & Recipes. Message frequency varies. Reply STOP to opt out.",
            "<h1>SMS Terms &amp; Conditions</h1>\n" + read_fragment("terms-body.html"),
        ),
    ]
    for path, current, title, description, main in static_pages:
        add(
            path,
            site["pagesLastmod"],
            render_document(
                site,
                path,
                title,
                description,
                main,
                current,
                extra_head=json_ld(site, title, description, path),
            ),
        )

    archive_description = "Every Receipts & Recipes diary post, listed by month and by store."
    add(
        "/archive/",
        site["pagesLastmod"],
        render_document(
            site,
            "/archive/",
            "Archive",
            archive_description,
            archive_main(receipts),
            "archive",
            extra_head=json_ld(site, "Archive", archive_description, "/archive/"),
        ),
    )

    by_month: dict[str, list[dict]] = {}
    by_store: dict[str, list[dict]] = {}
    for receipt in receipts:
        by_month.setdefault(month_key(receipt), []).append(receipt)
        by_store.setdefault(receipt["store"], []).append(receipt)

    for key, group in by_month.items():
        label = month_label(key)
        description = f"Receipt posts from {label}."
        lastmod = max(item.get("modified") or item["published"] for item in group)
        path = month_href(key)
        main = group_main(
            label,
            description,
            [("/", "Home"), ("/archive/", "Archive"), (None, label)],
            group,
        )
        add(
            path,
            lastmod,
            render_document(
                site,
                path,
                label,
                description,
                main,
                "archive",
                extra_head=json_ld(site, label, description, path),
            ),
        )

    seen_slugs: set[str] = set()
    for store, group in by_store.items():
        slug = slugify(store)
        if slug in seen_slugs:
            die(f"two stores share the slug {slug}")
        seen_slugs.add(slug)
        description = f"Receipt posts from {store}."
        lastmod = max(item.get("modified") or item["published"] for item in group)
        path = store_href(store)
        main = group_main(
            store,
            description,
            [("/", "Home"), ("/archive/", "Archive"), (None, store)],
            group,
        )
        add(
            path,
            lastmod,
            render_document(
                site,
                path,
                store,
                description,
                main,
                "archive",
                extra_head=json_ld(site, store, description, path),
            ),
        )

    for receipt in receipts:
        path = receipt_href(receipt)
        description = (
            f"{receipt['store']} receipt from {long_date(receipt['receiptDate'])}. "
            f"Order total {money(receipt)}."
        )
        if receipt.get("recipe"):
            description += f" Includes {receipt['recipe']['name']}."
        extra = json_ld(site, receipt["title"], description, path, receipt_extra(site, receipt))
        published = receipt["published"]
        modified = receipt.get("modified") or published
        extra += (
            f'\n<meta property="article:published_time" content="{esc(published)}">'
            f'\n<meta property="article:modified_time" content="{esc(modified)}">'
        )
        add(
            path,
            modified,
            render_document(
                site,
                path,
                receipt["title"],
                description,
                receipt_main(receipt),
                None,
                og_type="article",
                extra_head=extra,
            ),
        )

    write(
        "404.html",
        render_document(
            site,
            "/404.html",
            "Page not found",
            "That address is not on Receipts & Recipes.",
            """<h1>Page not found</h1>
<p>That address is not a page on Receipts &amp; Recipes.</p>
<p><a href="/">Home</a> · <a href="/archive/">Archive</a> · <a href="/contact.html">Contact</a></p>""",
            None,
            robots="noindex, follow",
            extra_head=json_ld(site, "Page not found", "That address is not on Receipts & Recipes.", "/404.html"),
        ),
    )
    write("sitemap.xml", build_sitemap(site, pages))
    write("feed.xml", build_feed(site, receipts))
    write("robots.txt", build_robots(site))
    print(f"built {len(pages)} public URLs plus 404, sitemap, feed, and robots")


if __name__ == "__main__":
    main()
