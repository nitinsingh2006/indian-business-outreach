#!/usr/bin/env python3
"""
Lightweight polling loop for Indian Business Outreach automation (10:00 AM daily).
Runs indefinitely, checking every 60 seconds if it's 10:00 AM and hasn't run yet today.
"""

import datetime
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path("/home/nitin/.gemini/antigravity/scratch/indian-business-outreach")
SCRIPT_PATH = BASE_DIR / "email-tool" / "daily_automation.py"
STATE_FILE = BASE_DIR / "email-tool" / ".last_run_date"


def main() -> None:
    print("Starting Indian Business Outreach background daemon (target time: 10:00 AM daily)...")
    while True:
        now = datetime.datetime.now()
        today_str = now.strftime("%Y-%m-%d")

        # Check if it's 10:00 AM (hour == 10, minute == 0) or close (minute == 0)
        if now.hour == 10 and now.minute == 0:
            last_run = STATE_FILE.read_text(encoding="utf-8").strip() if STATE_FILE.exists() else ""
            if last_run != today_str:
                print(f"[{now.isoformat()}] Triggering daily outreach run...")
                try:
                    result = subprocess.run(
                        ["python3", str(SCRIPT_PATH)],
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                    print(result.stdout)
                    if result.stderr:
                        print(result.stderr, file=sys.stderr)
                except Exception as exc:
                    print(f"Error running daily automation: {exc}", file=sys.stderr)

                STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
                STATE_FILE.write_text(today_str, encoding="utf-8")

        time.sleep(30)


if __name__ == "__main__":
    main()
