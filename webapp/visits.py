"""Statistiques de visites du site WEB (webapp/visits.py) : compteur sans cookie + page /admin/visites.

Chaque page vue (GET, HTML, hors robots et administrateurs) ajoute une ligne dans site_visits :
jour, page, appareil, provenance, et un identifiant de visiteur ANONYME (empreinte du jour, ni IP ni cookie stockes)."""
from __future__ import annotations

import hashlib
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from webapp import api as A

bp = Blueprint("admin_visits", __name__, url_prefix="/admin")
TABLE = "site_visits"
KEEP_DAYS, MAX_ROWS = 90, 50000
TZ = timezone(timedelta(hours=1))                      # heure du Cameroun
SKIP = ("/static", "/api", "/admin", "/push", "/boost", "/sw.js", "/uploads", "/health", "/favicon", "/manifest", "/downloads", "/robots", "/sitemap")
BOT = re.compile(r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp/|telegram|curl|wget|python|httpclient|headless|lighthouse|monitor|uptime|vercel", re.I)
ADMIN_ROLES = ("SUPER_ADMIN", "ADMIN", "ADMIN_CITY", "ADMIN_ZONE")


def _today():
    return datetime.now(TZ).date()


def _ip():
    return (request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0]).strip()


def _row():
    ua = request.headers.get("User-Agent", "")
    day = _today().isoformat()
    secret = os.getenv("WEB_SECRET_KEY", "immobile")
    ref = ""
    try:
        h = urlparse(request.headers.get("Referer", "")).netloc.lower().removeprefix("www.")
        ref = "" if (not h or h == request.host.lower().removeprefix("www.")) else h[:60]
    except Exception:
        pass
    path = request.path[:120]
    return {"day": day, "visitor": hashlib.sha256(f"{secret}|{day}|{_ip()}|{ua}".encode()).hexdigest()[:16], "path": path,
            "ref": ref or "direct", "device": "mobile" if re.search(r"Mobi|Android|iPhone", ua) else "ordinateur"}


# ------------------------------------------------------------------ stockage
def _local():
    A.db.data.setdefault(TABLE, [])
    return A.db.data[TABLE]


def _insert(row):
    if A.db.mode == "supabase":
        A.db.client.table(TABLE).insert(row).execute()
    else:
        _local().append(dict(row))


def _fetch(since_day):
    if A.db.mode != "supabase":
        return [r for r in _local() if r["day"] >= since_day]
    rows, start = [], 0
    while len(rows) < MAX_ROWS:
        page = (A.db.client.table(TABLE).select("day,visitor,path,ref,device").gte("day", since_day)
                .order("id").range(start, start + 999).execute().data or [])
        rows += page
        if len(page) < 1000:
            break
        start += 1000
    return rows


def _purge():
    cut = (_today() - timedelta(days=KEEP_DAYS)).isoformat()
    try:
        if A.db.mode == "supabase":
            A.db.client.table(TABLE).delete().lt("day", cut).execute()
        else:
            A.db.data[TABLE] = [r for r in _local() if r["day"] >= cut]
    except Exception as exc:
        print(f"[VISITES] purge : {exc!r}")


# ------------------------------------------------------------------ statistiques
def compute(rows, days):
    today = _today()
    keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    per_v, per_u = Counter(), defaultdict(set)
    pages, refs, devs, bien_hits = Counter(), Counter(), Counter(), Counter()
    for r in rows:
        if r["day"] not in keys or r["path"] == "/telecharger/apk":
            continue
        per_v[r["day"]] += 1
        per_u[r["day"]].add(r["visitor"])
        refs[r["ref"]] += 1
        devs[r["device"]] += 1
        if r["path"].startswith("/annonce/"):
            bien_hits[r["path"].split("/")[2]] += 1
            pages["Pages d'annonces"] += 1
        else:
            pages[r["path"]] += 1
    series = [{"day": k, "visits": per_v[k], "uniques": len(per_u[k])} for k in keys]
    apk = sum(1 for r in rows if r["path"] == "/telecharger/apk" and r["day"] in keys)
    return {"series": series, "visits": sum(per_v.values()), "uniques": sum(s["uniques"] for s in series),
            "today": per_v[today.isoformat()], "today_u": len(per_u[today.isoformat()]),
            "pages": pages.most_common(10), "refs": refs.most_common(8), "devs": dict(devs), "bien_hits": bien_hits.most_common(10),
            "apk": apk, "max": max([s["visits"] for s in series] + [1])}


# ------------------------------------------------------------------ routes
@bp.get("/visites")
def page():
    u = g.get("user")
    if not u:
        return redirect(url_for("login", next=request.full_path.rstrip("?")))
    if u.get("role") not in ADMIN_ROLES:
        abort(403)
    days = {"7": 7, "30": 30, "90": 90}.get(request.args.get("j", "30"), 30)
    err = ""
    try:
        _purge()
        rows = _fetch((_today() - timedelta(days=days - 1)).isoformat())
    except Exception as exc:
        print(f"[VISITES] lecture : {exc!r}")
        rows, err = [], "Le compteur n'est pas encore prêt : lancez sql_visites.sql dans Supabase."
    st = compute(rows, days)
    titles = {}
    for bid, _n in st["bien_hits"]:
        try:
            b = A.db.get_bien(bid)
            titles[bid] = (b or {}).get("titre") or "(annonce supprimée)"
        except Exception:
            titles[bid] = "(annonce)"
    return render_template("admin_visits.html", st=st, days=days, err=err, titles=titles, total_rows=len(rows))


def init_visits(app):
    app.register_blueprint(bp)

    @app.after_request
    def _count(resp):
        try:
            if request.method != "GET":
                return resp
            p = request.path
            apk = p == "/telecharger/apk" and resp.status_code in (200, 302)
            if not apk and (resp.status_code != 200 or resp.mimetype != "text/html" or p.startswith(SKIP)):
                return resp
            ua = request.headers.get("User-Agent", "")
            if not ua or BOT.search(ua) or request.headers.get("Purpose", "").lower() == "prefetch" or request.headers.get("Sec-Purpose"):
                return resp
            u = g.get("user")
            if u and u.get("role") in ADMIN_ROLES:
                return resp
            _insert(_row())
        except Exception as exc:                         # le compteur ne doit jamais casser une page
            print(f"[VISITES] {exc!r}"[:160])
        return resp
