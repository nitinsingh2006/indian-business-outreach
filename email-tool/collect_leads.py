"""
Public Indian business email collector (free sources, polite scraping).

- Searches DuckDuckGo HTML results for "<keyword> <city>"
- Filters out directory/social aggregators to target actual business websites
- Checks robots.txt before fetching any page
- Visits Home, Contact, and About pages with a 2-3s polite delay
- Extracts publicly listed business emails (ranking info@/contact@ first) and phones
- Outputs leads.csv with columns: business_name, owner_name, email, city
"""

import argparse
import base64
import csv
import html
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = BASE_DIR / "leads.csv"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = 10
MIN_DELAY_SEC = 2.0
MAX_DELAY_SEC = 3.0

# Aggregator/social domains that are not the business's own website
EXCLUDED_DOMAINS = {
    "justdial.com",
    "sulekha.com",
    "practo.com",
    "indiamart.com",
    "tradeindia.com",
    "lybrate.com",
    "whatclinic.com",
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "twitter.com",
    "x.com",
    "wikipedia.org",
    "yelp.com",
    "google.com",
    "goo.gl",
    "duckduckgo.com",
}

JUNK_LOCAL_PREFIXES = {
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "mailer-daemon",
    "postmaster",
    "bounce",
    "abuse",
    "spam",
    "example",
    "test",
    "yourname",
    "email",
    "sentry",
    "privacy",
    "gdpr",
    "webmaster",
}

JUNK_DOMAINS = {
    "example.com",
    "sentry.io",
    "wixpress.com",
    "squarespace.com",
    "wordpress.com",
    "schema.org",
    "w3.org",
}

JUNK_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".pdf",
    ".ico",
)

PREFERRED_PREFIXES = (
    "info",
    "contact",
    "hello",
    "enquiry",
    "inquiry",
    "appointment",
    "appointments",
    "clinic",
    "support",
    "care",
    "sales",
    "office",
    "desk",
    "admin",
    "team",
)

EMAIL_REGEX = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b")
PHONE_REGEX = re.compile(r"(?:\+91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}\b")


class PageParser(HTMLParser):
    """Lightweight HTML parser to extract title, links, and visible text."""

    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.skip_tag = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_dict = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self.skip_tag = True
        elif tag == "title":
            self.in_title = True
        elif tag == "a" and attr_dict.get("href"):
            self._current_href = attr_dict["href"]
            self._current_link_text = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript"):
            self.skip_tag = False
        elif tag == "title":
            self.in_title = False
        elif tag == "a" and self._current_href is not None:
            text = " ".join(self._current_link_text).strip()
            self.links.append((self._current_href, text))
            self._current_href = None
            self._current_link_text = []

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if not self.skip_tag:
            self.text_parts.append(data)
            if self._current_href is not None:
                self._current_link_text.append(data)


def polite_delay() -> None:
    """Sleep 2-3 seconds between HTTP requests."""
    time.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC))


def fetch_url(url: str) -> str | None:
    """Fetch URL HTML text with timeout and safe error handling."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-IN,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            content_type = resp.headers.get("Content-Type", "")
            if "text/html" not in content_type and "xhtml" not in content_type:
                return None
            raw = resp.read(1_000_000)  # Cap at 1 MB
            return raw.decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def is_allowed_by_robots(
    url: str,
    robots_cache: dict[str, urllib.robotparser.RobotFileParser],
) -> bool:
    """Check robots.txt for the target URL's origin."""
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        rp.set_url(robots_url)
        try:
            req = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=5) as resp:
                lines = resp.read(200_000).decode("utf-8", errors="ignore").splitlines()
            rp.parse(lines)
        except Exception:
            # If robots.txt is missing/unreachable, allow fetching
            rp.parse([])
        robots_cache[origin] = rp
    return robots_cache[origin].can_fetch(USER_AGENT, url)


def is_excluded_domain(url: str) -> bool:
    """Return True if URL belongs to a directory or social media site."""
    host = urllib.parse.urlparse(url).netloc.lower().lstrip("www.")
    return any(host == d or host.endswith("." + d) for d in EXCLUDED_DOMAINS)


def unwrap_ddg_url(href: str) -> str:
    """Extract target URL from DuckDuckGo redirect links."""
    if "duckduckgo.com/l/?" in href:
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return qs["uddg"][0]
    if href.startswith("//"):
        return "https:" + href
    return href


def unwrap_bing_url(href: str) -> str:
    """Decode Bing tracking links (u=a1<base64url>) to the real target URL."""
    if "bing.com/ck/a" in href:
        parsed = urllib.parse.urlparse(html.unescape(href))
        qs = urllib.parse.parse_qs(parsed.query)
        u_val = (qs.get("u") or [""])[0]
        if u_val.startswith("a1"):
            b64 = u_val[2:]
            b64 += "=" * (-len(b64) % 4)
            try:
                return base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
            except Exception:
                return ""
    return href


def filter_candidate_urls(raw_urls: list[str], max_sites: int) -> list[str]:
    """Deduplicate by origin and remove directory/social aggregator domains."""
    seen_origins: set[str] = set()
    websites: list[str] = []
    for target in raw_urls:
        if not target.startswith(("http://", "https://")):
            continue
        if is_excluded_domain(target):
            continue
        parsed = urllib.parse.urlparse(target)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in seen_origins:
            seen_origins.add(origin)
            websites.append(target)
        if len(websites) >= max_sites:
            break
    return websites


def search_duckduckgo(query: str, max_sites: int) -> list[str]:
    """Search DuckDuckGo HTML results and return unique business website URLs."""
    encoded = urllib.parse.urlencode({"q": f"{query} India"})
    search_url = f"https://html.duckduckgo.com/html/?{encoded}"
    body = fetch_url(search_url)
    if not body:
        return []

    parser = PageParser()
    parser.feed(body)
    targets = [unwrap_ddg_url(html.unescape(href)) for href, _ in parser.links]
    return filter_candidate_urls(targets, max_sites)


def search_bing(query: str, max_sites: int) -> list[str]:
    """Fallback free search via Bing India results."""
    encoded = urllib.parse.urlencode({"q": f"{query} India", "cc": "IN", "setlang": "en"})
    search_url = f"https://www.bing.com/search?{encoded}"
    body = fetch_url(search_url)
    if not body:
        return []

    raw_links = re.findall(r'<h2><a[^>]+href="(https?://[^"]+)"', body)
    targets = [unwrap_bing_url(href) for href in raw_links]
    return filter_candidate_urls(targets, max_sites)


def is_valid_business_email(email: str) -> bool:
    """Filter out image filenames, noreply addresses, and junk domains."""
    email = email.strip().lower()
    if any(email.endswith(ext) for ext in JUNK_EXTENSIONS):
        return False
    if "@" not in email:
        return False
    local, domain = email.split("@", 1)
    if domain in JUNK_DOMAINS or "." not in domain:
        return False
    if any(local == prefix or local.startswith(prefix + ".") or local.startswith(prefix + "_") for prefix in JUNK_LOCAL_PREFIXES):
        return False
    return True


def score_email(email: str, site_host: str) -> tuple[int, str]:
    """Rank emails so info@/contact@ and same-domain addresses come first."""
    email = email.lower()
    local, domain = email.split("@", 1)
    score = 0
    if domain == site_host or site_host.endswith("." + domain):
        score += 10
    if local in PREFERRED_PREFIXES:
        score += 5
    elif any(local.startswith(p) for p in PREFERRED_PREFIXES):
        score += 3
    return (-score, email)


def clean_business_name(title: str, fallback_host: str) -> str:
    """Derive a clean business name from the page <title>."""
    if not title:
        return fallback_host
    cleaned = html.unescape(" ".join(title.split()))
    for sep in (" | ", " - ", " – ", " — ", " : "):
        if sep in cleaned:
            cleaned = cleaned.split(sep, 1)[0].strip()
    return cleaned[:80] or fallback_host


def extract_contacts_from_html(body: str, base_url: str) -> tuple[str, list[str], list[str], list[str]]:
    """Parse HTML for title, candidate emails, phones, and contact/about subpage URLs."""
    parser = PageParser()
    parser.feed(body)

    title = "".join(parser.title_parts).strip()
    visible_text = " ".join(parser.text_parts)

    raw_emails = set(EMAIL_REGEX.findall(visible_text))
    subpages: list[str] = []
    base_host = urllib.parse.urlparse(base_url).netloc.lower()

    for href, link_text in parser.links:
        href_clean = href.strip()
        if href_clean.lower().startswith("mailto:"):
            addr = href_clean[7:].split("?", 1)[0].strip()
            if addr:
                raw_emails.add(addr)
            continue

        abs_url = urllib.parse.urljoin(base_url, href_clean)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != base_host:
            continue

        combined = f"{parsed.path} {link_text}".lower()
        if any(k in combined for k in ("contact", "about", "reach-us", "reach_us")):
            clean_sub = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if clean_sub not in subpages and clean_sub != base_url:
                subpages.append(clean_sub)

    valid_emails = [e.lower() for e in raw_emails if is_valid_business_email(e)]
    phones = list(dict.fromkeys(PHONE_REGEX.findall(visible_text)))
    return title, valid_emails, phones, subpages[:4]


def scrape_business_site(
    site_url: str,
    robots_cache: dict[str, urllib.robotparser.RobotFileParser],
) -> dict | None:
    """Visit Home, Contact, and About pages of a site to extract business info."""
    parsed = urllib.parse.urlparse(site_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    site_host = parsed.netloc.lower().lstrip("www.")

    if not is_allowed_by_robots(site_url, robots_cache):
        print(f"[SKIP - robots.txt] {origin}")
        return None

    home_html = fetch_url(site_url)
    if not home_html:
        return None

    title, emails, phones, subpages = extract_contacts_from_html(home_html, site_url)
    business_name = clean_business_name(title, site_host)

    # Fallback common paths if no Contact/About links were found in nav
    if not subpages:
        subpages = [f"{origin}/contact", f"{origin}/contact-us", f"{origin}/about"]

    all_emails = set(emails)
    all_phones = list(phones)

    for sub_url in subpages[:3]:
        if not is_allowed_by_robots(sub_url, robots_cache):
            continue
        polite_delay()
        sub_html = fetch_url(sub_url)
        if not sub_html:
            continue
        _, sub_emails, sub_phones, _ = extract_contacts_from_html(sub_html, sub_url)
        all_emails.update(sub_emails)
        for p in sub_phones:
            if p not in all_phones:
                all_phones.append(p)

    if not all_emails:
        return None

    best_email = sorted(all_emails, key=lambda e: score_email(e, site_host))[0]
    return {
        "business_name": business_name,
        "owner_name": "",
        "email": best_email,
        "phone": all_phones[0] if all_phones else "",
    }


def load_existing_emails(csv_path: Path) -> set[str]:
    """Load already-saved emails from leads.csv to avoid duplicates."""
    existing: set[str] = set()
    if not csv_path.exists():
        return existing
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            email = (row.get("email") or "").strip().lower()
            if email:
                existing.add(email)
    return existing


def save_leads(csv_path: Path, rows: list[dict], append: bool) -> None:
    """Write or append leads to leads.csv with required columns."""
    fieldnames = ["business_name", "owner_name", "email", "city"]
    write_header = not append or not csv_path.exists() or csv_path.stat().st_size == 0
    mode = "a" if append else "w"
    with csv_path.open(mode, encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect publicly listed Indian business emails into leads.csv."
    )
    parser.add_argument("keyword", help='Search keyword, e.g. "dental clinic"')
    parser.add_argument("city", help='Target Indian city, e.g. "Indore"')
    parser.add_argument(
        "--max-sites",
        type=int,
        default=15,
        help="Max business websites to inspect (default: 15)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output CSV path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="Append to existing leads.csv instead of overwriting",
    )
    args = parser.parse_args()

    query = f"{args.keyword} {args.city}".strip()
    print(f"Searching DuckDuckGo for: {query!r} ...")
    websites = search_duckduckgo(query, args.max_sites)
    if not websites:
        print("DuckDuckGo returned no results; falling back to Bing Search...")
        websites = search_bing(query, args.max_sites)
    print(f"Found {len(websites)} candidate business website(s).")

    if not websites:
        print("No websites found. Try another keyword or check network access.")
        return

    robots_cache: dict[str, urllib.robotparser.RobotFileParser] = {}
    seen_emails = load_existing_emails(args.output) if args.append else set()
    collected: list[dict] = []

    for idx, site_url in enumerate(websites, start=1):
        print(f"[{idx}/{len(websites)}] Visiting {site_url} ...")
        polite_delay()
        result = scrape_business_site(site_url, robots_cache)
        if not result:
            print("  -> No public business email found.")
            continue

        email = result["email"]
        if email in seen_emails:
            print(f"  -> [SKIP duplicate] {email}")
            continue

        seen_emails.add(email)
        result["city"] = args.city
        collected.append(result)
        phone_note = f" | phone: {result['phone']}" if result["phone"] else ""
        print(f"  -> [FOUND] {result['business_name']} <{email}>{phone_note}")

    if collected:
        save_leads(args.output, collected, append=args.append)
        print(f"\nSaved {len(collected)} lead(s) to {args.output}")
    else:
        print("\nNo new business emails collected.")


if __name__ == "__main__":
    main()
