"""Check every site in sites.json and email when one goes down or comes back.

State lives in state.json (committed by the workflow) so an alert is sent on
the change, not on every run. While a site stays down, a reminder goes out
every REMIND_MINUTES.
"""
import json
import os
import smtplib
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText

TIMEOUT = 20
RETRY_DELAY = 30
REMIND_MINUTES = 60
BD = timezone(timedelta(hours=6))
HERE = os.path.dirname(os.path.abspath(__file__))


def check(url):
    """Return None when up, else a short reason."""
    req = urllib.request.Request(url, headers={"User-Agent": "site-monitor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            if 200 <= res.status < 400:
                return None
            return f"HTTP {res.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:  # timeout, DNS, TLS, refused
        return type(e).__name__ + (f": {e.reason}" if hasattr(e, "reason") else "")


def bd_time(iso):
    return datetime.fromisoformat(iso).astimezone(BD).strftime("%d %b %Y, %I:%M %p")


def duration(since_iso, now):
    mins = int((now - datetime.fromisoformat(since_iso)).total_seconds() // 60)
    return f"{mins // 60}h {mins % 60}m" if mins >= 60 else f"{mins}m"


def send(subject, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = f"Site Monitor <{os.environ['SMTP_USER']}>"
    msg["To"] = os.environ["ALERT_TO"]
    port = int(os.environ.get("SMTP_PORT") or 465)
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls()
    with server:
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        server.send_message(msg)
    print(f"Email sent: {subject}")


def main():
    test_mode = "--test" in sys.argv
    sites = json.load(open(os.path.join(HERE, "sites.json")))
    state_path = os.path.join(HERE, "state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    now = datetime.now(timezone.utc)

    # Two strikes: a site is down only if it fails twice, RETRY_DELAY apart.
    failing = {s["url"]: check(s["url"]) for s in sites}
    if any(failing.values()):
        time.sleep(RETRY_DELAY)
        for url, reason in failing.items():
            if reason:
                failing[url] = check(url)

    went_down, came_up, still_down = [], [], []
    for s in sites:
        url, reason = s["url"], failing[s["url"]]
        prev = state.get(url, {})
        if reason:
            if not prev.get("down"):
                state[url] = {"down": True, "since": now.isoformat(), "reason": reason, "alerted": now.isoformat()}
                went_down.append((s, reason))
            else:
                prev["reason"] = reason
                still_down.append((s, prev))
        elif prev.get("down"):
            came_up.append((s, prev))
            state[url] = {"down": False}
        else:
            state[url] = {"down": False}
        print(f"{'DOWN' if reason else 'up  '}  {s['name']:<28} {reason or ''}")

    # Reminder while something stays down.
    remind = [
        (s, st) for s, st in still_down
        if (now - datetime.fromisoformat(st["alerted"])).total_seconds() >= REMIND_MINUTES * 60
    ]
    for _, st in remind:
        st["alerted"] = now.isoformat()

    json.dump(state, open(state_path, "w"), indent=2, sort_keys=True)

    stamp = now.astimezone(BD).strftime("%d %b %Y, %I:%M %p")
    down_now = [s for s in sites if failing[s["url"]]]
    lines = []
    if went_down:
        lines.append("WENT DOWN:")
        lines += [f"  ✗ {s['name']} — {s['url']}\n    reason: {r}" for s, r in went_down]
    if remind:
        lines.append("STILL DOWN:")
        lines += [f"  ✗ {s['name']} — down {duration(st['since'], now)} (since {bd_time(st['since'])})\n    reason: {st['reason']}" for s, st in remind]
    if came_up:
        lines.append("BACK UP:")
        lines += [f"  ✓ {s['name']} — was down {duration(st['since'], now)} (since {bd_time(st['since'])})" for s, st in came_up]

    if test_mode:
        status = "\n".join(f"  {'✗ DOWN' if failing[s['url']] else '✓ up  '}  {s['name']}  {failing[s['url']] or ''}" for s in sites)
        send("[Site Monitor] Test email — monitoring is working",
             f"This is a test. Alerts like this will come when a site goes down or recovers.\n\nStatus at {stamp} (Bangladesh time):\n{status}\n")
        return

    if not lines:
        return
    whole_vps = len(down_now) == len(sites)
    if went_down or remind:
        subject = ("🚨 VPS DOWN — all sites unreachable" if whole_vps
                   else f"🚨 DOWN: {', '.join(s['name'] for s in down_now)}")
    else:
        subject = f"✅ Back up: {', '.join(s['name'] for s, _ in came_up)}"
    hint = ("\nAll sites are down at once, so the VPS itself is likely down "
            "(Hostinger hPanel → VPS → check status / restart).\n") if whole_vps else ""
    send(f"[Site Monitor] {subject}", f"Checked at {stamp} (Bangladesh time).\n{hint}\n" + "\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
