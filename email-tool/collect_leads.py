"""
Public Indian business email & phone/WhatsApp collector (free sources, polite scraping).

- Searches DuckDuckGo HTML (falls back to Bing India) for "<keyword> <city>"
- Filters out directory/social aggregators to target actual business websites
- Checks robots.txt before fetching any page
- Visits Home, Contact, and About pages with a 2-3s polite delay
- Extracts publicly listed business emails, Indian phone/WhatsApp numbers, and business names
- Outputs leads.csv (business_name, owner_name, email, phone, city)
- Generates whatsapp_view.html with one-click wa.me/91XXXXXXXXXX?text=... links
"""

import argparse
import base64
import csv
import html
import json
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
DEFAULT_WHATSAPP_HTML = BASE_DIR / "whatsapp_view.html"
DEFAULT_FORM_LINK = "https://nitinsingh2006.github.io/indian-business-outreach/"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = 10
MIN_DELAY_SEC = 2.0
MAX_DELAY_SEC = 3.0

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
PHONE_REGEX = re.compile(
    r"(?:\+91[\s\-]?|91[\s\-]?|0)?[6-9]\d{2}[\s\-]?\d{3}[\s\-]?\d{4}\b"
    r"|(?:\+91[\s\-]?|91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}\b"
)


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
            raw = resp.read(1_000_000)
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
    if any(
        local == prefix or local.startswith(prefix + ".") or local.startswith(prefix + "_")
        for prefix in JUNK_LOCAL_PREFIXES
    ):
        return False
    return True


def normalize_indian_phone(raw: str) -> str:
    """Normalize Indian mobile number to +91XXXXXXXXXX, or return '' if invalid."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}"
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return f"+91{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return f"+{digits}"
    return ""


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


def extract_contacts_from_html(
    body: str, base_url: str
) -> tuple[str, list[str], list[str], list[str]]:
    """Parse HTML for title, emails, Indian phones/WhatsApp numbers, and subpages."""
    parser = PageParser()
    parser.feed(body)

    title = "".join(parser.title_parts).strip()
    visible_text = " ".join(parser.text_parts)

    raw_emails = set(EMAIL_REGEX.findall(visible_text))
    raw_phones: list[str] = list(PHONE_REGEX.findall(visible_text))
    subpages: list[str] = []
    base_host = urllib.parse.urlparse(base_url).netloc.lower()

    for href, link_text in parser.links:
        href_clean = href.strip()
        lower_href = href_clean.lower()

        if lower_href.startswith("mailto:"):
            addr = href_clean[7:].split("?", 1)[0].strip()
            if addr:
                raw_emails.add(addr)
            continue

        if lower_href.startswith("tel:"):
            raw_phones.insert(0, href_clean[4:].strip())
            continue

        if "wa.me/" in lower_href or "api.whatsapp.com/send" in lower_href:
            # Prefer explicit WhatsApp links first
            raw_phones.insert(0, href_clean)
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
    normalized_phones: list[str] = []
    for p in raw_phones:
        norm = normalize_indian_phone(p)
        if norm and norm not in normalized_phones:
            normalized_phones.append(norm)

    return title, valid_emails, normalized_phones, subpages[:4]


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

    if not all_emails and not all_phones:
        return None

    best_email = (
        sorted(all_emails, key=lambda e: score_email(e, site_host))[0]
        if all_emails
        else ""
    )
    return {
        "business_name": business_name,
        "owner_name": "",
        "email": best_email,
        "phone": all_phones[0] if all_phones else "",
    }


def load_existing_keys(csv_path: Path) -> tuple[set[str], set[str]]:
    """Load existing emails and phones from leads.csv to avoid duplicates."""
    emails: set[str] = set()
    phones: set[str] = set()
    if not csv_path.exists():
        return emails, phones
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            e = (row.get("email") or "").strip().lower()
            p = normalize_indian_phone(row.get("phone") or "")
            if e:
                emails.add(e)
            if p:
                phones.add(p)
    return emails, phones


def read_all_leads(csv_path: Path) -> list[dict]:
    """Read all rows from leads.csv."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_leads(csv_path: Path, rows: list[dict], append: bool) -> None:
    """Write or append leads to leads.csv with columns: business_name, owner_name, email, phone, city."""
    fieldnames = ["business_name", "owner_name", "email", "phone", "city"]
    write_header = not append or not csv_path.exists() or csv_path.stat().st_size == 0
    mode = "a" if append else "w"
    with csv_path.open(mode, encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def generate_whatsapp_html(
    leads: list[dict], output_html: Path, form_link: str
) -> None:
    """Generate a simple local HTML view with one-click manual WhatsApp chat links."""
    leads_json = json.dumps(leads, ensure_ascii=False)
    form_link_json = json.dumps(form_link)
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>WhatsApp Outreach Leads</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f1f5f9;
      color: #0f172a;
      padding: 20px 16px 40px;
    }}
    .wrap {{ max-width: 960px; margin: 0 auto; }}
    .card {{
      background: #fff;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      padding: 18px 20px;
      margin-bottom: 16px;
    }}
    h1 {{ margin: 0 0 6px; font-size: 1.3rem; }}
    .muted {{ color: #64748b; font-size: 0.9rem; margin: 0; }}
    label {{ display: block; font-size: 0.85rem; font-weight: 600; margin: 12px 0 6px; }}
    textarea {{
      width: 100%;
      font: inherit;
      font-size: 0.92rem;
      padding: 10px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
    th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
    th {{ font-size: 0.78rem; text-transform: uppercase; color: #64748b; }}
    .wa-btn {{
      display: inline-block;
      background: #16a34a;
      color: #fff;
      text-decoration: none;
      font-weight: 600;
      font-size: 0.84rem;
      padding: 7px 12px;
      border-radius: 7px;
      white-space: nowrap;
    }}
    .wa-btn:hover {{ background: #15803d; }}
    .no-phone {{ color: #94a3b8; font-size: 0.84rem; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>WhatsApp Outreach List</h1>
      <p class="muted">Click "Chat on WhatsApp" to open a pre-filled message in WhatsApp and send manually.</p>
      <label for="msg-template">Intro Message Template (supports {{business_name}} and {{form_link}}):</label>
      <textarea id="msg-template" rows="3">Namaste {{business_name}} ji! Hum Indian businesses ko unke daily operations aur customer follow-ups aasaan banane mein help kar rahe hain. Agar 2 minute hon toh yeh form dekhein: {{form_link}}</textarea>
    </div>

    <div class="card" style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Business</th>
            <th>City</th>
            <th>Phone</th>
            <th>Email</th>
            <th>WhatsApp Action</th>
          </tr>
        </thead>
        <tbody id="leads-body"></tbody>
      </table>
    </div>
  </div>

  <script>
    const LEADS = {leads_json};
    const FORM_LINK = {form_link_json};
    const templateEl = document.getElementById("msg-template");
    const tbody = document.getElementById("leads-body");

    function esc(s) {{
      return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
    }}

    function toWaDigits(raw) {{
      const d = String(raw || "").replace(/\\D/g, "");
      if (d.length === 10 && /^[6-9]/.test(d)) return "91" + d;
      if (d.length === 11 && d.startsWith("0")) return "91" + d.slice(1);
      if (d.length === 12 && d.startsWith("91")) return d;
      return "";
    }}

    function render() {{
      const tpl = templateEl.value;
      tbody.innerHTML = LEADS.map((lead) => {{
        const waDigits = toWaDigits(lead.phone);
        const msg = tpl
          .replace(/\\{{business_name\\}}/g, lead.business_name || "Sir/Ma'am")
          .replace(/\\{{form_link\\}}/g, FORM_LINK);
        const action = waDigits
          ? `<a class="wa-btn" href="https://wa.me/${{waDigits}}?text=${{encodeURIComponent(msg)}}" target="_blank" rel="noopener">Chat on WhatsApp</a>`
          : '<span class="no-phone">No WhatsApp</span>';
        return `<tr>
          <td><strong>${{esc(lead.business_name)}}</strong></td>
          <td>${{esc(lead.city)}}</td>
          <td>${{esc(lead.phone) || "-"}}</td>
          <td>${{esc(lead.email) || "-"}}</td>
          <td>${{action}}</td>
        </tr>`;
      }}).join("");
    }}

    templateEl.addEventListener("input", render);
    render();
  </script>
</body>
</html>
"""
    output_html.write_text(html_content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect publicly listed Indian business emails & phones into leads.csv."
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
        "--whatsapp-html",
        type=Path,
        default=DEFAULT_WHATSAPP_HTML,
        help=f"Output WhatsApp click-to-chat HTML (default: {DEFAULT_WHATSAPP_HTML})",
    )
    parser.add_argument(
        "--form-link",
        default=DEFAULT_FORM_LINK,
        help="Form URL used in the pre-filled WhatsApp intro message",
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
    seen_emails, seen_phones = (
        load_existing_keys(args.output) if args.append else (set(), set())
    )
    collected: list[dict] = []

    for idx, site_url in enumerate(websites, start=1):
        print(f"[{idx}/{len(websites)}] Visiting {site_url} ...")
        polite_delay()
        result = scrape_business_site(site_url, robots_cache)
        if not result:
            print("  -> No public email or Indian phone found.")
            continue

        email = result["email"]
        phone = result["phone"]
        if (email and email in seen_emails) or (not email and phone in seen_phones):
            print(f"  -> [SKIP duplicate] {email or phone}")
            continue

        if email:
            seen_emails.add(email)
        if phone:
            seen_phones.add(phone)

        result["city"] = args.city
        collected.append(result)
        print(
            f"  -> [FOUND] {result['business_name']} | "
            f"email: {email or '-'} | phone: {phone or '-'}"
        )

    if collected:
        save_leads(args.output, collected, append=args.append)
        all_rows = read_all_leads(args.output)
        generate_whatsapp_html(all_rows, args.whatsapp_html, args.form_link)
        print(f"\nSaved {len(collected)} lead(s) to {args.output}")
        print(f"Generated WhatsApp view: {args.whatsapp_html}")
    else:
        print("\nNo new business leads collected.")


if __name__ == "__main__":
    main()
