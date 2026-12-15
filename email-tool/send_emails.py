"""
Cold outreach email sender via Gmail SMTP.

Features:
- Reads leads from leads.csv (business_name, owner_name, email, city)
- Loads Gmail credentials & form link from .env (zero external dependencies)
- Enforces a 40 emails/day limit across runs using sent_log.csv
- Waits a random 60-120 seconds between emails
- Skips already-sent emails and emails listed in unsubscribe.csv
- Logs every SENT / FAILED attempt to sent_log.csv
"""

import argparse
import csv
import os
import random
import smtplib
import time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
LEADS_FILE = BASE_DIR / "leads.csv"
UNSUBSCRIBE_FILE = BASE_DIR / "unsubscribe.csv"
LOG_FILE = BASE_DIR / "sent_log.csv"

DEFAULT_DAILY_LIMIT = 20
MIN_DELAY_SEC = 60
MAX_DELAY_SEC = 120

SUBJECT_TEMPLATE = "Brief Inquiry Regarding {business_name}"

BODY_TEMPLATE = """Dear {greeting},

I hope this message finds you well. My name is {sender_name}, and our team of software developers in Indore works with businesses in {city} to streamline {operations_focus}.

We would value your perspective on any operational challenges {business_name} currently faces. If you have two minutes, please share your thoughts via this brief form:
{form_link}

Our team will personally review your submission and follow up with you.

Thank you very much for your time and consideration.

Warm regards,
{sender_name}

---
If you would prefer not to receive further emails, please reply 'No' and we will not contact you again.
"""

BUSINESS_TYPE_FOCUS = (
    (("dental", "clinic", "hospital", "medical", "health", "doctor"),
     "patient scheduling, billing, and clinic records"),
    (("ca ", "chartered", "account", "tax", "audit", "law", "legal", "advocate"),
     "client documentation, compliance reminders, and billing workflows"),
    (("coaching", "institute", "school", "academy", "college", "tuition"),
     "student admissions, fee tracking, and parent communication"),
    (("restaurant", "cafe", "bakery", "sweets", "food", "hotel", "catering"),
     "order management, billing, and customer engagement"),
    (("retail", "store", "shop", "electronics", "hardware", "mart", "traders"),
     "inventory tracking, billing, and customer follow-ups"),
    (("real estate", "property", "builders", "realty", "housing"),
     "client inquiries, site visit scheduling, and follow-ups"),
    (("gym", "fitness", "yoga", "wellness", "studio"),
     "membership renewals, attendance, and member communication"),
    (("startup", "tech", "software", "agency", "consult", "digital"),
     "client onboarding, project tracking, and operational workflows"),
)
DEFAULT_OPERATIONS_FOCUS = "billing, customer follow-ups, and inventory workflows"


def infer_operations_focus(lead: dict) -> str:
    """Return a formal operations phrase tailored to the business type."""
    haystack = " ".join([
        (lead.get("business_type") or ""),
        (lead.get("keyword") or ""),
        (lead.get("business_name") or ""),
    ]).lower()
    for keywords, focus in BUSINESS_TYPE_FOCUS:
        if any(kw in haystack for kw in keywords):
            return focus
    return DEFAULT_OPERATIONS_FOCUS


def load_env(path: Path) -> dict:
    """Load key=value pairs from a .env file into a dictionary."""
    env = {}
    if not path.exists():
        return env
    with path.open("r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def load_email_set(csv_path: Path, status_filter: str | None = None) -> set[str]:
    """Read normalized lowercase emails from a CSV, optionally filtered by status."""
    emails: set[str] = set()
    if not csv_path.exists():
        return emails
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = (row.get("email") or "").strip().lower()
            if not email:
                continue
            if status_filter and (row.get("status") or "").strip().upper() != status_filter:
                continue
            emails.add(email)
    return emails


def count_sent_today(log_path: Path, today_prefix: str) -> int:
    """Count how many emails were successfully sent today."""
    if not log_path.exists():
        return 0
    count = 0
    with log_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts = (row.get("timestamp") or "").strip()
            status = (row.get("status") or "").strip().upper()
            if status == "SENT" and ts.startswith(today_prefix):
                count += 1
    return count


def append_log(log_path: Path, email: str, business_name: str, status: str, error: str = "") -> None:
    """Append a single send result to sent_log.csv."""
    file_exists = log_path.exists() and log_path.stat().st_size > 0
    with log_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "email", "business_name", "status", "error"])
        writer.writerow([
            datetime.now().isoformat(timespec="seconds"),
            email,
            business_name,
            status,
            error,
        ])


def build_message(
    sender_email: str,
    sender_name: str,
    lead: dict,
    form_link: str,
) -> EmailMessage:
    """Create a personalized formal English EmailMessage for a lead."""
    business_name = (lead.get("business_name") or "").strip() or "your business"
    owner_name = (lead.get("owner_name") or "").strip()
    city = (lead.get("city") or "").strip() or "India"
    recipient_email = (lead.get("email") or "").strip()

    greeting = owner_name if owner_name else f"{business_name} team"
    operations_focus = infer_operations_focus(lead)

    msg = EmailMessage()
    msg["From"] = f"{sender_name} <{sender_email}>"
    msg["To"] = recipient_email
    msg["Subject"] = SUBJECT_TEMPLATE.format(business_name=business_name)
    msg.set_content(
        BODY_TEMPLATE.format(
            greeting=greeting,
            sender_name=sender_name,
            business_name=business_name,
            city=city,
            operations_focus=operations_focus,
            form_link=form_link,
        )
    )
    return msg


def load_leads(leads_path: Path) -> list[dict]:
    """Load leads from leads.csv."""
    if not leads_path.exists():
        raise FileNotFoundError(f"Leads file not found: {leads_path}")
    with leads_path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def get_daily_limit(env: dict) -> int:
    """Resolve DAILY_LIMIT from .env or environment, defaulting to 10."""
    raw = env.get("DAILY_LIMIT") or os.getenv("DAILY_LIMIT", "")
    try:
        val = int(raw)
        return val if val > 0 else DEFAULT_DAILY_LIMIT
    except (ValueError, TypeError):
        return DEFAULT_DAILY_LIMIT


def main() -> None:
    parser = argparse.ArgumentParser(description="Send cold outreach emails via Gmail SMTP.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview emails without sending or waiting between sends.",
    )
    parser.add_argument(
        "--test-to",
        nargs="+",
        metavar="EMAIL",
        help="Send test emails to specific addresses instead of reading leads.csv.",
    )
    args = parser.parse_args()

    env = load_env(ENV_FILE)
    gmail_email = env.get("GMAIL_EMAIL") or os.getenv("GMAIL_EMAIL", "")
    gmail_password = env.get("GMAIL_APP_PASSWORD") or os.getenv("GMAIL_APP_PASSWORD", "")
    form_link = env.get("FORM_LINK") or os.getenv("FORM_LINK", "")
    sender_name = env.get("SENDER_NAME") or os.getenv("SENDER_NAME", "Nitin")
    daily_limit = get_daily_limit(env)

    if not args.dry_run and (not gmail_email or not gmail_password or not form_link):
        raise SystemExit(
            "Missing GMAIL_EMAIL, GMAIL_APP_PASSWORD, or FORM_LINK in email-tool/.env"
        )

    if not form_link:
        form_link = "https://example.com/form"

    today_str = datetime.now().strftime("%Y-%m-%d")
    sent_today = count_sent_today(LOG_FILE, today_str)
    remaining_quota = max(0, daily_limit - sent_today)

    if args.test_to:
        to_send = [
            {
                "business_name": f"Test Business {i}",
                "owner_name": "",
                "email": addr.strip(),
                "city": "Indore",
                "business_type": "startup",
            }
            for i, addr in enumerate(args.test_to, start=1)
            if addr.strip()
        ]
    else:
        if remaining_quota == 0:
            print(f"Daily limit of {daily_limit} emails already reached for {today_str}.")
            return

        unsubscribed = load_email_set(UNSUBSCRIBE_FILE)
        already_sent = load_email_set(LOG_FILE, status_filter="SENT")
        leads = load_leads(LEADS_FILE)

        # Filter eligible leads before opening SMTP connection
        queue = []
        for lead in leads:
            email = (lead.get("email") or "").strip().lower()
            if not email:
                continue
            if email in unsubscribed:
                print(f"[SKIP - Unsubscribed] {email}")
                continue
            if email in already_sent:
                print(f"[SKIP - Already Sent] {email}")
                continue
            queue.append(lead)

        to_send = queue[:remaining_quota]
        if not to_send:
            print("No new leads to email.")
            return

        print(
            f"Sending {len(to_send)} email(s) today "
            f"(sent earlier today: {sent_today}/{daily_limit})."
        )

    if args.dry_run:
        for idx, lead in enumerate(to_send, start=1):
            msg = build_message(gmail_email or "you@gmail.com", sender_name, lead, form_link)
            print(f"\n--- [DRY RUN {idx}/{len(to_send)}] To: {msg['To']} ---")
            print(f"Subject: {msg['Subject']}")
            print(msg.get_content())
        return

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(gmail_email, gmail_password)

        for idx, lead in enumerate(to_send):
            email = (lead.get("email") or "").strip()
            business_name = (lead.get("business_name") or "").strip()
            msg = build_message(gmail_email, sender_name, lead, form_link)

            try:
                smtp.send_message(msg)
                append_log(LOG_FILE, email, business_name, "SENT")
                print(f"[{idx + 1}/{len(to_send)}] SENT -> {email} ({business_name})")
            except Exception as exc:
                append_log(LOG_FILE, email, business_name, "FAILED", str(exc))
                print(f"[{idx + 1}/{len(to_send)}] FAILED -> {email}: {exc}")

            # Wait 60-120s between emails, but not after the last one
            if idx < len(to_send) - 1:
                delay = random.randint(MIN_DELAY_SEC, MAX_DELAY_SEC)
                print(f"Waiting {delay} seconds before next email...")
                time.sleep(delay)

    print("Done.")


if __name__ == "__main__":
    main()
