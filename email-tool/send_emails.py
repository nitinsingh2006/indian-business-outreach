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

DAILY_LIMIT = 40
MIN_DELAY_SEC = 60
MAX_DELAY_SEC = 120

SUBJECT_TEMPLATE = "{business_name} ke liye ek chhota sa sawaal"

BODY_TEMPLATE = """Namaste {greeting},

Main {sender_name} bol raha hoon. Maine {business_name} ({city}) ke baare mein dekha aur ek quick sawaal poochna tha.

Hum Indian businesses ko unke daily operations (jaise payment follow-ups, customer inquiries, aur manual register/Excel ka kaam) aasaan banane mein help kar rahe hain.

Agar aapke paas 2 minute hain, toh kya aap yeh chhota sa form bhar sakte hain? Isse humein samajh aayega ki aapke business mein sabse bada challenge kya hai:
{form_link}

Koi sales pitch nahi hai — sirf aapka feedback chahiye.

Dhanyavaad,
{sender_name}

---
Agar aap aage emails nahi chahte, toh bas "No" reply kar dijiye. Hum aapko list se hata denge.
"""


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
    """Create a personalized Hinglish EmailMessage for a lead."""
    business_name = (lead.get("business_name") or "").strip() or "aapke business"
    owner_name = (lead.get("owner_name") or "").strip()
    city = (lead.get("city") or "").strip() or "India"
    recipient_email = (lead.get("email") or "").strip()

    greeting = f"{owner_name} ji" if owner_name else "Sir/Ma'am"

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Send cold outreach emails via Gmail SMTP.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview emails without sending or waiting between sends.",
    )
    args = parser.parse_args()

    env = load_env(ENV_FILE)
    gmail_email = env.get("GMAIL_EMAIL") or os.getenv("GMAIL_EMAIL", "")
    gmail_password = env.get("GMAIL_APP_PASSWORD") or os.getenv("GMAIL_APP_PASSWORD", "")
    form_link = env.get("FORM_LINK") or os.getenv("FORM_LINK", "")
    sender_name = env.get("SENDER_NAME") or os.getenv("SENDER_NAME", "Nitin")

    if not args.dry_run and (not gmail_email or not gmail_password or not form_link):
        raise SystemExit(
            "Missing GMAIL_EMAIL, GMAIL_APP_PASSWORD, or FORM_LINK in email-tool/.env"
        )

    if not form_link:
        form_link = "https://example.com/form"

    today_str = datetime.now().strftime("%Y-%m-%d")
    sent_today = count_sent_today(LOG_FILE, today_str)
    remaining_quota = max(0, DAILY_LIMIT - sent_today)

    if remaining_quota == 0:
        print(f"Daily limit of {DAILY_LIMIT} emails already reached for {today_str}.")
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
        f"(sent earlier today: {sent_today}/{DAILY_LIMIT})."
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
