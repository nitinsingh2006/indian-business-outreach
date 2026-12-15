# Indian Business Lead Collection & Cold Outreach System

A simple, zero-cost lead-collection form + Python Gmail outreach tool for Indian businesses.

## Project Structure

```text
indian-business-outreach/
├── landing-page/
│   ├── index.html          # Mobile-first lead form
│   ├── styles.css          # Clean responsive styling
│   └── script.js           # Form validation + Google Sheets submit
├── google-apps-script/
│   └── Code.gs             # Google Apps Script Web App backend
├── email-tool/
│   ├── send_emails.py      # Gmail SMTP outreach script (Python stdlib only)
│   ├── leads.csv           # Input leads (business_name, owner_name, email, city)
│   ├── unsubscribe.csv     # Emails to skip ("No" replies)
│   └── .env.example        # Template for Gmail & form link config
└── README.md
```

---

## Step 1: Deploy Google Sheets Backend (Google Apps Script)

1. Go to [Google Sheets](https://sheets.google.com) and create a new spreadsheet (e.g., `Business Leads`).
2. In the menu, click **Extensions > Apps Script**.
3. Delete any existing code in `Code.gs` and paste the contents of `google-apps-script/Code.gs`.
4. Click **Save** (`Ctrl+S` / `Cmd+S`).
5. Click **Deploy > New deployment**.
6. Click the gear icon next to **Select type** and choose **Web app**.
7. Set:
   - **Description:** `Lead Form Webhook`
   - **Execute as:** `Me`
   - **Who has access:** `Anyone`
8. Click **Deploy**, authorize the permissions when prompted (click *Advanced > Go to ... (unsafe)* if Google shows an unverified app warning for your own script).
9. Copy the **Web app URL** (ends with `/exec`).

> Note: On the first form submission, the script automatically creates a `Leads` tab with bold headers (`Timestamp`, `Name`, `Business Name & Type`, `City`, `WhatsApp Number`, `Biggest Problem`, `Current Handling`).

---

## Step 2: Configure & Host the Landing Page (Free)

1. Open `landing-page/script.js` and replace `YOUR_GOOGLE_APPS_SCRIPT_WEB_APP_URL` with your copied `/exec` URL.
2. Host `landing-page/` for free using any static host:
   - **Netlify Drop:** Drag and drop the `landing-page` folder onto [app.netlify.com/drop](https://app.netlify.com/drop).
   - **GitHub Pages / Cloudflare Pages:** Push the repo and point it to `landing-page/`.
3. Copy your live form URL (e.g., `https://your-site.netlify.app`) to use in `FORM_LINK`.

---

## Step 3: Set Up Gmail App Password & Email Tool

1. Enable **2-Step Verification** on your Google Account (required for App Passwords).
2. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords), create an App Password (e.g., named `Outreach Script`), and copy the 16-character password.
3. In `email-tool/`:
   - Copy `.env.example` to `.env` and fill in `GMAIL_EMAIL`, `GMAIL_APP_PASSWORD`, `SENDER_NAME`, and `FORM_LINK`.
   - Add your target businesses to `leads.csv` (`business_name,owner_name,email,city`).
   - Whenever someone replies `"No"`, add their email to `unsubscribe.csv` so they are skipped in future runs.

### Email Tool Behavior
- **Daily limit:** Max `40` emails per day (tracked across runs via `sent_log.csv`).
- **Random delay:** Waits `60–120` seconds between consecutive emails.
- **Deduplication:** Skips any email already marked `SENT` in `sent_log.csv` or listed in `unsubscribe.csv`.
- **Logging:** Every `SENT` or `FAILED` attempt is recorded in `email-tool/sent_log.csv`.

---

## All Commands (Copy & Run)

```bash
# 1. Go to the project folder
cd /home/nitin/.gemini/antigravity/scratch/indian-business-outreach

# 2. Preview the landing page locally (open http://localhost:8000 in your browser)
python3 -m http.server 8000 --directory landing-page

# 3. Create your .env file from the template (then edit it with your Gmail App Password & FORM_LINK)
cp email-tool/.env.example email-tool/.env

# 4. Dry-run the email tool (previews emails without sending or waiting)
python3 email-tool/send_emails.py --dry-run

# 5. Send emails for real (up to 40/day, 60-120s delay between mails)
python3 email-tool/send_emails.py
```
