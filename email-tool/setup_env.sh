#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/.env"
DEFAULT_FORM_LINK="https://nitinsingh2006.github.io/indian-business-outreach/"

echo "=== Indian Business Outreach: Email Configuration ==="

read -r -p "Enter GMAIL_EMAIL: " GMAIL_EMAIL
read -r -s -p "Enter GMAIL_APP_PASSWORD (hidden): " GMAIL_APP_PASSWORD
echo ""
read -r -p "Enter SENDER_NAME: " SENDER_NAME

if [[ -z "${GMAIL_EMAIL}" || -z "${GMAIL_APP_PASSWORD}" || -z "${SENDER_NAME}" ]]; then
  echo "Error: GMAIL_EMAIL, GMAIL_APP_PASSWORD, and SENDER_NAME are all required." >&2
  exit 1
fi

cat > "${ENV_FILE}" <<EOF
GMAIL_EMAIL=${GMAIL_EMAIL}
GMAIL_APP_PASSWORD=${GMAIL_APP_PASSWORD}
SENDER_NAME=${SENDER_NAME}
FORM_LINK=${DEFAULT_FORM_LINK}
DAILY_LIMIT=10
EOF

chmod 600 "${ENV_FILE}"
echo "Saved configuration to ${ENV_FILE} with permissions 600 (password hidden)."
