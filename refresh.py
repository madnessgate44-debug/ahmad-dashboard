#!/usr/bin/env python3
"""Regenerate the dashboard data.

Reads data.json (the curated log), refreshes the facts that live outside it —
every published URL is fetched, every repo is read from the GitHub API — and
writes data.json + data.js. Nothing is invented: a check that fails is written
as a failed check, not filled in.

Run:  python3 refresh.py
Env:  GITHUB_TOKEN (optional; raises the API rate limit in CI)
"""
import json, os, re, sys, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data.json")
CAIRO = timezone(timedelta(hours=2))
UA = {"User-Agent": "ahmad-dashboard-refresh/1.0", "Accept": "application/vnd.github+json"}

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
MONTHS = {12: "ديسمبر", 11: "نوفمبر", 10: "أكتوبر", 1: "يناير"}


def ar(n):
    return str(n).translate(AR_DIGITS)


def get(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        req.add_header("Authorization", "Bearer " + token)
    return urllib.request.urlopen(req, timeout=timeout)


def check_url(url):
    """True only if the page really answers."""
    try:
        with get(url) as r:
            body = r.read(4096)
            return r.status < 400 and len(body) > 0
    except urllib.error.HTTPError as e:
        return e.code < 400
    except Exception:
        return False


def gh(path):
    try:
        with get("https://api.github.com" + path) as r:
            return json.load(r)
    except Exception as e:
        print(f"  ! github {path}: {e}", file=sys.stderr)
        return None


def human(dt):
    local = dt.astimezone(CAIRO)
    return f"{ar(local.day)} {MONTHS.get(local.month, local.strftime('%m'))} · {ar(local.hour % 12 or 12)}:{ar(local.minute):0>2} {'ص' if local.hour < 12 else 'م'}"


def main():
    with open(DATA, encoding="utf-8") as f:
        d = json.load(f)

    # 1. every published link is fetched, never assumed
    for app in d.get("apps", []):
        if app.get("live"):
            app["live_ok"] = check_url(app["live"])
            print(f"  link {'ok ' if app['live_ok'] else 'BAD'} {app['live']}")

    # 2. every repo: last push + newest pull request
    for app in d.get("apps", []):
        repo = app.get("repo") or ""
        m = re.match(r"https://github\.com/([^/]+)/([^/]+)/?$", repo)
        if not m:
            continue
        owner, name = m.group(1), m.group(2)
        info = gh(f"/repos/{owner}/{name}")
        prs = gh(f"/repos/{owner}/{name}/pulls?state=all&per_page=1&sort=updated&direction=desc")
        bits = []
        if prs:
            p = prs[0]
            when = p.get("updated_at") or p.get("created_at")
            if when:
                dt = datetime.fromisoformat(when.replace("Z", "+00:00"))
                bits.append(f"PR #{p['number']} — {human(dt)}")
        if info and info.get("pushed_at") and not bits:
            dt = datetime.fromisoformat(info["pushed_at"].replace("Z", "+00:00"))
            bits.append(f"آخر دفعة — {human(dt)}")
        if bits:
            app["last_activity"] = bits[0]
        if info:
            app["open_issues"] = info.get("open_issues_count")

    # 3. counts are computed from the file, not typed by hand
    tasks = d.get("tasks", [])
    d["headline"] = {
        "active": len([n for n in d.get("now", []) if not n.get("dim")]),
        "done": len([t for t in tasks if t.get("status") == "done"]),
        "claim": len([t for t in tasks if t.get("status") == "claim"]),
        "waiting": len(d.get("waiting", [])),
    }

    now = datetime.now(CAIRO)
    d["generated_at"] = now.isoformat(timespec="seconds")
    d["generated_label"] = f"آخر تحديث {ar(now.hour % 12 or 12)}:{ar(now.minute):0>2} {'ص' if now.hour < 12 else 'م'}"

    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(os.path.join(HERE, "data.js"), "w", encoding="utf-8") as f:
        f.write("window.DATA = ")
        json.dump(d, f, ensure_ascii=False)
        f.write(";\n")
    print(f"wrote data.json + data.js — {d['generated_label']}")


if __name__ == "__main__":
    main()
