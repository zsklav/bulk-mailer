"""Simple local UI for the bulk mailer. Run: python ui.py  then open http://127.0.0.1:8765

Only listens on this computer. Saves settings to .env, template.html and recipients.csv.
The email password is written to .env and is never sent back to the browser.
"""
import base64
import csv
import io
import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

from dotenv import dotenv_values

HOST, PORT = "127.0.0.1", 8765
ROOT = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(ROOT, ".env")
TEMPLATE_PATH = os.path.join(ROOT, "template.html")
CSV_PATH = os.path.join(ROOT, "recipients.csv")
USED_PATH = os.path.join(ROOT, "recipients_used.csv")
RESUME_PATH = os.path.join(ROOT, "resume.pdf")
EMAIL_RE = re.compile(r"^[^@\s,]+@[^@\s,]+\.[^@\s,]+$")

SETTING_KEYS = ["SMTP_USER", "SENDER_NAME", "SUBJECT", "BATCH_SIZE", "SEND_HOURS", "UTC_OFFSET"]

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Bulk Mailer</title>
<style>
body{font-family:Arial,sans-serif;background:#faf7f5;color:#2b2b2b;max-width:720px;margin:24px auto;padding:0 16px}
h1{font-size:22px} h2{font-size:15px;margin:22px 0 6px}
input,textarea{width:100%;box-sizing:border-box;padding:8px;border:1px solid #cfc6c0;border-radius:6px;font:14px Arial}
textarea{min-height:130px;font-family:Consolas,monospace}
.row{display:flex;gap:10px}.row>div{flex:1}
button{background:#c8643c;color:#fff;border:0;border-radius:6px;padding:10px 16px;font-size:14px;cursor:pointer;margin:12px 8px 0 0}
button.alt{background:#2b2b2b}
a.link{color:#c8643c;cursor:pointer;font-size:13px}
pre{background:#2b2b2b;color:#eee;padding:10px;border-radius:6px;white-space:pre-wrap;min-height:40px}
small{color:#777}
.hide{display:none}
</style></head><body>
<h1>Bulk Mailer</h1>

<div id="setup" class="hide">
<h2>Step 1: Your account</h2>
<small>Done once. Saved on this computer only.</small>
<input id="SENDER_NAME" placeholder="Your name" style="margin-top:8px">
<input id="SMTP_USER" placeholder="Your Gmail address" style="margin-top:8px">
<input id="SMTP_PASS" type="password" placeholder="Gmail app password (16 letters)" style="margin-top:8px">
<small id="passnote"></small><br>
<button onclick="saveAccount()">Save and continue</button>
<a id="cancelSetup" class="link hide" onclick="show('main')">Cancel</a>
</div>

<div id="main" class="hide">
<small>Sending as <b id="who"></b> &nbsp; <a class="link" onclick="show('setup')">Change account</a></small>
<h2>Subject</h2>
<input id="SUBJECT" placeholder="Application | {name} | {company}">
<small>{name} and {company} fill in by themselves.</small>
<h2>Email</h2>
<textarea id="template" placeholder="Write your email. Use {greeting}, {company}, {name}, {email}."></textarea>
<h2>Contacts</h2>
<input id="csvfile" type="file" accept=".csv,text/csv,text/plain" onchange="loadCsv()">
<small>CSV columns: email, company, name. Or paste below.</small>
<textarea id="contacts" placeholder="email,company,name&#10;recipient@example.com,ABC Ltd,Riya"></textarea>
<small id="counts"></small>
<h2>Resume (PDF)</h2>
<input id="resume" type="file" accept="application/pdf"><small id="resumenote"></small>
<h2><a class="link" onclick="$('more').classList.toggle('hide')">More options</a></h2>
<div id="more" class="hide"><div class="row">
<div><input id="BATCH_SIZE" placeholder="Emails per run (10)"></div>
<div><input id="SEND_HOURS" placeholder="Hours, e.g. 9-18"></div>
<div><input id="UTC_OFFSET" placeholder="UTC offset, e.g. 5.5"></div></div></div>
<button onclick="save()">Save</button>
<button class="alt" onclick="run('test')">Send test to me</button>
<button class="alt" onclick="run('send')">Send next batch</button>
</div>
<pre id="out"></pre>
<script>
const $=id=>document.getElementById(id);
const keys=%KEYS%;
function show(v){ $('setup').classList.toggle('hide',v!=='setup'); $('main').classList.toggle('hide',v!=='main'); }
async function api(path,body){
  const r=await fetch(path,{method:body?'POST':'GET',headers:{'X-UI':'1','Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  return r.json();
}
async function load(first){
  const s=await api('/api/state');
  keys.forEach(k=>{ if(s.settings[k]!==undefined && document.activeElement!==$(k)) $(k).value=s.settings[k]; });
  if(!$('template').value) $('template').value=s.template;
  $('contacts').value=s.contacts;
  $('who').textContent=s.settings.SENDER_NAME+' <'+s.settings.SMTP_USER+'>';
  $('passnote').textContent=s.has_pass?' Password saved. Leave empty to keep it.':'';
  $('counts').textContent=s.left+' left, '+s.used+' already sent';
  $('resumenote').textContent=s.has_resume?' resume.pdf saved':' none yet';
  if(first){ show(s.setup_done?'main':'setup'); }
  $('cancelSetup').classList.toggle('hide',!s.setup_done);
}
function loadCsv(){
  const f=$('csvfile').files[0]; if(!f) return;
  const r=new FileReader(); r.onload=()=>{$('contacts').value=r.result; $('out').textContent='CSV loaded. Press Save.';}; r.readAsText(f);
}
function readFile(f){return new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});}
async function saveAccount(){
  const settings={SENDER_NAME:$('SENDER_NAME').value.trim(),SMTP_USER:$('SMTP_USER').value.trim()};
  if($('SMTP_PASS').value) settings.SMTP_PASS=$('SMTP_PASS').value;
  const r=await api('/api/save',{settings});
  $('SMTP_PASS').value='';
  const s=await api('/api/state');
  if(!s.setup_done){ $('out').textContent='Fill name, Gmail and app password.'; return; }
  $('out').textContent='Account saved.'; await load(false); show('main');
}
async function save(){
  const body={settings:{},template:$('template').value,contacts:$('contacts').value};
  ['SUBJECT','BATCH_SIZE','SEND_HOURS','UTC_OFFSET'].forEach(k=>body.settings[k]=$(k).value.trim());
  if($('resume').files[0]) body.resume=await readFile($('resume').files[0]);
  const r=await api('/api/save',body);
  $('out').textContent=r.ok?'Saved.':'Error: '+r.error;
  $('resume').value=''; $('csvfile').value=''; load(false);
}
async function run(mode){
  if(mode==='send' && !confirm('Send the next batch to real people?')) return;
  $('out').textContent='Saving...';
  await save();
  $('out').textContent='Working...';
  const r=await api('/api/run',{mode});
  $('out').textContent=r.output; load(false);
}
load(true);
</script></body></html>
"""


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def count_rows(path):
    try:
        with open(path, newline="", encoding="utf-8") as f:
            return max(sum(1 for r in csv.reader(f) if r) - 1, 0)
    except OSError:
        return 0


def contacts_text():
    rows = []
    try:
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.append(f"{r.get('email', '')},{r.get('company_name', '')},{r.get('name', '')}")
    except OSError:
        pass
    return "email,company,name\n" + "\n".join(rows) if rows else ""


def quote(v):
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def save_state(data):
    env = dict(dotenv_values(ENV_PATH))
    for k, v in (data.get("settings") or {}).items():
        if k in SETTING_KEYS + ["SMTP_PASS"] and isinstance(v, str) and "\n" not in v:
            if v == "" and k != "SMTP_PASS":
                env.pop(k, None)
            elif v != "":
                env[k] = v
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("".join(f"{k}={quote(str(v))}\n" for k, v in env.items() if v is not None))

    if data.get("template", "").strip():
        with open(TEMPLATE_PATH, "w", encoding="utf-8") as f:
            f.write(data["template"])

    if data.get("contacts") is not None:
        rows, seen = [], set()
        table = [[x.strip() for x in r] for r in csv.reader(io.StringIO(data["contacts"])) if r]
        idx = {"email": 0, "company": 1, "name": 2}
        if table and not EMAIL_RE.match(table[0][0]):  # first row is a header
            head = [h.lower() for h in table.pop(0)]
            for key in idx:
                for i, h in enumerate(head):
                    if key in h and not (key == "name" and ("company" in h or "email" in h)):
                        idx[key] = i
                        break
        for r in table:
            get = lambda k: r[idx[k]] if idx[k] < len(r) else ""
            email = get("email")
            if not EMAIL_RE.match(email) or email.lower() in seen:
                continue
            seen.add(email.lower())
            rows.append([email, get("company") or "NA", get("name")])
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["email", "company_name", "name"])
            w.writerows(rows)

    if data.get("resume"):
        raw = base64.b64decode(data["resume"])
        if not raw.startswith(b"%PDF"):
            raise ValueError("Resume must be a PDF")
        with open(RESUME_PATH, "wb") as f:
            f.write(raw)


def run_mailer(mode):
    env = dotenv_values(ENV_PATH)
    missing = [k for k in ("SMTP_USER", "SMTP_PASS", "SENDER_NAME") if not env.get(k)]
    if missing:
        return "Fill in these first: " + ", ".join(missing) + ". Then try again."
    if mode == "test":
        code = ("import bulk_mailer as b;"
                "print('Test result:', b.send_email(b.SMTP_USER, 'Test Company', "
                "'resume.pdf' if __import__('os').path.exists('resume.pdf') else None), 'to', b.SMTP_USER)")
        cmd = [sys.executable, "-c", code]
    else:
        cmd = [sys.executable, "bulk_mailer.py"]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=600)
    return (p.stdout + p.stderr).strip() or "(no output)"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _local_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._local_ok():
            return self._send(403, "{}")
        if self.path == "/":
            return self._send(200, PAGE.replace("%KEYS%", json.dumps(SETTING_KEYS)), "text/html")
        if self.path == "/api/state" and self.headers.get("X-UI"):
            env = dotenv_values(ENV_PATH)
            state = {
                "settings": {k: env.get(k, "") for k in SETTING_KEYS},
                "has_pass": bool(env.get("SMTP_PASS")),
                "setup_done": all(env.get(k) for k in ("SMTP_USER", "SMTP_PASS", "SENDER_NAME")),
                "has_resume": os.path.exists(RESUME_PATH),
                "template": read_text(TEMPLATE_PATH) or read_text(os.path.join(ROOT, "template.example.html")),
                "contacts": contacts_text(),
                "left": count_rows(CSV_PATH),
                "used": count_rows(USED_PATH),
            }
            return self._send(200, json.dumps(state))
        self._send(404, "{}")

    def do_POST(self):
        # Reject requests from other web pages: need our header and a local host.
        if not self._local_ok() or not self.headers.get("X-UI"):
            return self._send(403, "{}")
        length = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(length) or b"{}")
        try:
            if self.path == "/api/save":
                save_state(data)
                return self._send(200, json.dumps({"ok": True}))
            if self.path == "/api/run" and data.get("mode") in ("test", "send"):
                return self._send(200, json.dumps({"output": run_mailer(data["mode"])}))
        except Exception as e:  # shown to the user in the page
            return self._send(200, json.dumps({"ok": False, "error": str(e), "output": f"Error: {e}"}))
        self._send(404, "{}")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"Open http://{HOST}:{PORT}  (Ctrl+C to stop)")
    server = HTTPServer((HOST, PORT), Handler)
    if "--open-browser" in sys.argv:
        import webbrowser
        webbrowser.open(f"http://{HOST}:{PORT}")
    server.serve_forever()
