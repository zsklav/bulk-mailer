import os
import csv
import sys
import html
import smtplib
import random
import time
import base64
import logging
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# Load environment variables
load_dotenv()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
SENDER_NAME = os.getenv("SENDER_NAME", "")

# Everything below is set in .env (or GitHub Secrets/Variables). No code edits needed.
SUBJECT = os.getenv("SUBJECT", "Application | {name} | {company}")   # {name}, {company} allowed
TEMPLATE_FILE = os.getenv("TEMPLATE_FILE", "template.html")          # your email body
RESUME_FILE = os.getenv("RESUME_FILE", "resume.pdf")                 # optional attachment
SOURCE_CSV = os.getenv("SOURCE_CSV", "recipients.csv")               # columns: email,company_name,name (name is optional)
USED_CSV = os.getenv("USED_CSV", "recipients_used.csv")              # sent addresses move here
SOURCE_FIELDS = ["email", "company_name", "name"]
USED_FIELDS = ["email", "company_name", "name", "sent_at", "status"]
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 10))
MIN_DELAY = int(os.getenv("MIN_DELAY", 2))
MAX_DELAY = int(os.getenv("MAX_DELAY", 5))
# Stop the run early after this many back-to-back failures (bad login, network, quota).
MAX_CONSECUTIVE_FAILURES = 3

# Optional send window. Leave SEND_HOURS empty to send any time.
# Example: SEND_HOURS=9-18 and UTC_OFFSET=5.5 sends only weekdays 09:00-17:59 IST.
SEND_HOURS = os.getenv("SEND_HOURS", "").strip()
LOCAL_TZ = timezone(timedelta(hours=float(os.getenv("UTC_OFFSET", "0"))))
# Optional open-tracking. Set TRACKING_URL to your Apps Script web-app URL to embed
# a 1x1 pixel keyed to each recipient, so opens get logged to your Sheet. Leave it
# unset (the default) to disable — no pixel is added and behaviour is unchanged.
TRACKING_URL = os.getenv("TRACKING_URL", "").strip()


def _inject_tracking(html_content, to_email):
    """Embed a per-recipient open-tracking pixel if TRACKING_URL is configured."""
    if not TRACKING_URL:
        return html_content
    tid = base64.urlsafe_b64encode((to_email or "").encode("utf-8")).decode("ascii").rstrip("=")
    sep = "&" if "?" in TRACKING_URL else "?"
    pixel = (f'<img src="{TRACKING_URL}{sep}id={tid}" width="1" height="1" alt=""'
             f' style="border:0;width:1px;height:1px;">')
    if "</body>" in html_content:
        return html_content.replace("</body>", pixel + "</body>", 1)
    return html_content + pixel


def _display_company(company_name):
    return "your company" if company_name in ("NA", "", None) else company_name


def create_apply_content(company_name, greeting=""):
    """Build subject and body from TEMPLATE_FILE.

    Fills {name} (you), {email} (your address), {company} and {greeting} (the recipient).
    """
    company = html.escape(_display_company(company_name))
    name = html.escape(SENDER_NAME)
    subject = SUBJECT.replace("{name}", SENDER_NAME).replace("{company}", _display_company(company_name))
    with open(TEMPLATE_FILE, encoding="utf-8") as f:
        body = f.read()
    greet = html.escape((greeting or "").strip() or "Hiring Team")
    body = (body.replace("{name}", name).replace("{email}", html.escape(SMTP_USER or ""))
            .replace("{company}", company).replace("{greeting}", greet))
    return subject, body


def send_email(to_email, company_name, resume_path=None, greeting=""):
    """Send the application email via SMTP.

    Returns "sent"; "rejected" when the server refuses this address (retrying won't
    help); or "error" for anything else (login, network, quota) worth retrying later.
    """
    subject, html_content = create_apply_content(company_name, greeting)
    html_content = _inject_tracking(html_content, to_email)

    try:
        # Create message (use 'mixed' for attachments, not 'alternative')
        msg = MIMEMultipart('mixed')
        msg['From'] = f"{SENDER_NAME} <{SMTP_USER}>"
        msg['To'] = to_email
        msg['Subject'] = subject

        # Attach HTML content
        html_part = MIMEText(html_content, 'html')
        msg.attach(html_part)

        # Attach resume if provided
        if resume_path and os.path.exists(resume_path):
            with open(resume_path, "rb") as attachment:
                part = MIMEBase('application', 'octet-stream')
                part.set_payload(attachment.read())
            encoders.encode_base64(part)
            part.add_header(
                'Content-Disposition',
                f'attachment; filename="{os.path.basename(resume_path)}"'
            )
            msg.attach(part)

        # Connect and send
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as smtp:
            smtp.starttls()
            smtp.login(SMTP_USER, SMTP_PASS)
            smtp.send_message(msg)

        logging.info(f"✅ Sent to {to_email} ({company_name})")
        return "sent"

    except smtplib.SMTPRecipientsRefused as e:
        logging.error(f"🚫 Address refused, won't retry: {to_email} ({company_name}): {e}")
        return "rejected"
    except Exception as e:
        logging.error(f"❌ Failed to send to {to_email} ({company_name}): {e}")
        return "error"


def read_rows(csv_path):
    """Read a CSV into a list of dicts (empty list if the file doesn't exist)."""
    if not os.path.exists(csv_path):
        return []
    with open(csv_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(csv_path, fieldnames, rows):
    """Atomically rewrite a CSV."""
    tmp_path = csv_path + ".tmp"
    with open(tmp_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp_path, csv_path)


def in_send_window(now=None):
    """True if no window is set, or it is a weekday inside SEND_HOURS (e.g. "9-18")."""
    if not SEND_HOURS:
        return True
    start, end = (int(x) for x in SEND_HOURS.split("-"))
    local = (now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ)
    return local.weekday() < 5 and start <= local.hour < end


def send_batch(source_csv, used_csv, resume_path=None, batch_size=BATCH_SIZE, min_delay=MIN_DELAY, max_delay=MAX_DELAY):
    """Email the next `batch_size` addresses in the queue and move each one to the used list.

    Both files are saved after every send, so a crash can never cause a re-send. An
    address that fails with a temporary error stays in the queue for the next run.
    """
    queue = read_rows(source_csv)
    used = read_rows(used_csv)
    used_emails = {(r.get("email") or "").strip().lower() for r in used}

    # Drop blank rows and any address already in the used list (e.g. a run that was
    # interrupted between saving the two files).
    pending = [r for r in queue
               if (r.get("email") or "").strip() and (r.get("email") or "").strip().lower() not in used_emails]
    if len(pending) != len(queue):
        logging.info(f"🧹 Removed {len(queue) - len(pending)} blank/already-used rows from {source_csv}")
        write_rows(source_csv, SOURCE_FIELDS, pending)

    logging.info(f"📂 {len(pending)} addresses left in {source_csv}; sending up to {batch_size} this run")
    if not pending:
        logging.info("✅ Queue is empty. Nothing to send.")
        return 0

    sent = consecutive_failures = 0
    for row in list(pending):
        if sent >= batch_size:
            break

        email_addr = row["email"].strip()
        company_name = (row.get("company_name") or "").strip() or "NA"
        greeting = (row.get("name") or "").strip()
        status = send_email(email_addr, company_name, resume_path, greeting)

        if status in ("sent", "rejected"):
            consecutive_failures = 0
            sent += status == "sent"
            pending.remove(row)
            used.append({
                "email": email_addr,
                "company_name": company_name,
                "name": greeting,
                "sent_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": status,
            })
            # Save the used list first: if the run dies between the two writes, the
            # address is in both files and gets cleaned out of the queue next run.
            write_rows(used_csv, USED_FIELDS, used)
            write_rows(source_csv, SOURCE_FIELDS, pending)
        else:
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                logging.error(f"🛑 {consecutive_failures} failures in a row; stopping this run.")
                break

        # Small random gap between emails
        if sent < batch_size and pending:
            time.sleep(random.randint(min_delay, max_delay))

    logging.info(f"📈 Sent this run: {sent} | Left in {source_csv}: {len(pending)} | Total in {used_csv}: {len(used)}")
    return sent


if __name__ == "__main__":
    missing = [k for k, v in {"SMTP_USER": SMTP_USER, "SMTP_PASS": SMTP_PASS, "SENDER_NAME": SENDER_NAME}.items() if not v]
    if missing:
        sys.exit(f"Missing settings: {', '.join(missing)}. Fill them in .env (see .env.example).")
    for path in (TEMPLATE_FILE, SOURCE_CSV):
        if not os.path.exists(path):
            sys.exit(f"File not found: {path}")

    logging.info("Bulk mailer started")
    if not in_send_window():
        logging.info(f"Outside the send window ({SEND_HOURS}, weekdays). Nothing sent.")
        sys.exit(0)

    resume_path = RESUME_FILE if os.path.exists(RESUME_FILE) else None
    if not resume_path:
        logging.warning(f"{RESUME_FILE} not found. Emails go without attachment.")

    send_batch(SOURCE_CSV, USED_CSV, resume_path)
    logging.info("Bulk mailer finished")
