# Bulk Mailer

A local Python app for sending personalized HTML emails from your own SMTP account.
Use the browser UI to set up your account, edit the message, import a CSV, attach
an optional resume, send a test to yourself, and send the next batch.

## Quick start on Windows

1. Install [Python 3.11 or newer](https://www.python.org/downloads/). Select **Add Python to PATH** during installation.
2. Download this repository with **Code > Download ZIP** and extract it, or clone it:

   ```powershell
   git clone https://github.com/zsklav/bulk-mailer.git
   cd bulk-mailer
   ```

3. Double-click **setup.bat** once to install the dependency in a local virtual environment.
4. Double-click **start_ui.bat**. The app opens at <http://127.0.0.1:8765>.
5. Enter your own name, Gmail address and Gmail app password. For Gmail, see
   [Google's app password instructions](https://support.google.com/accounts/answer/185833).
6. Customize the example email, import your own contacts, and optionally upload your PDF resume.
7. Click **Save**, then **Send test to me**. After checking the test email, click **Send next batch**.

Keep the terminal open while using the app. Press Ctrl+C in the terminal to stop it.
The app listens on your computer only. There is no scheduled sending in this repository.

## macOS and Linux

```bash
git clone https://github.com/zsklav/bulk-mailer.git
cd bulk-mailer
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python ui.py --open-browser
```

Then follow the account and message setup steps above.

## Contacts and personalization

Import a CSV or paste contacts into the UI. Both `company` and `company_name`
headers work in the UI; the command line expects `company_name`.

```csv
email,company_name,name
recipient@example.com,Example Company,Alex
```

Replace the sample with your own intended recipients. Supported email placeholders:

| Placeholder | Replaced with |
| --- | --- |
| `{greeting}` | Recipient name, or `Hiring Team` if empty |
| `{company}` | Recipient company, or `your company` if empty/NA |
| `{name}` | Your sender name |
| `{email}` | Your sender email address |

The subject supports `{name}` and `{company}`. The default batch size is 10.
Successful sends and permanently rejected addresses move to `recipients_used.csv`;
temporary failures stay in the queue. Review failed sends before retrying.

### Sample email body

Paste this HTML into the **Email** field. Replace the project sentence with
your own experience and keep the placeholders for personalization.

```html
<p>Hi {greeting},</p>
<p>I'm interested in software engineering internships at <strong>{company}</strong>.</p>
<p>I recently built a Python app that turns CSV files into weekly sales reports.</p>
<p>Could you point me to the right person to contact about internship openings?</p>
<p>Thanks,<br>{name}<br>{email}</p>
```

## Command line (optional)

Copy `.env.example` to `.env`, `template.example.html` to `template.html`, and
`recipients.csv.example` to `recipients.csv`. Fill in your credentials, customize
the template, and replace the example contacts. Place an optional attachment at
`resume.pdf`, or change `RESUME_FILE` in `.env`.

Run from the project folder:

```powershell
# Windows, after setup.bat
.venv\Scripts\python.exe bulk_mailer.py
```

```bash
# macOS / Linux
.venv/bin/python bulk_mailer.py
```

For another SMTP provider, configure `SMTP_HOST` and `SMTP_PORT` in `.env`.
The sender connects with SMTP STARTTLS. Optional `SEND_HOURS=9-18` and
`UTC_OFFSET=5.5` restrict a run to weekdays 09:00-17:59 at that offset.
These settings restrict when a manually started run is allowed; they do not schedule it.

## Personal files

Each person supplies their own account, contacts, email text and attachment.
`.env`, CSV files, PDFs, custom HTML templates, logs and virtual environments
are ignored by Git. The app saves the account password in the local `.env` file;
it does not return the password to the UI. Keep that file on your own computer.

This public repository contains only application code and examples. It does not
include private recipient lists, sent history, credentials, resumes or scheduled
email workflows from the original checkout.

## Credits

Prepared from the customized local checkout of
[zsklav/bulk_mailer](https://github.com/zsklav/bulk_mailer). Original code includes
work by Sagar Kori and the source project's contributors. This copy retains the
core mailer and local UI and adds generic setup instructions and examples.
