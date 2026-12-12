"""Administration WEB : reglages (mode payant, versions APK, maintenance, liens, tarifs) et stockage (webapp/admin_extra.py).
Memes fonctionnalites que l'espace administrateur de l'application mobile. Reserve au SUPER ADMIN."""
from __future__ import annotations

import re
from datetime import datetime
from functools import wraps

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from webapp import api as A
from webapp import payments as P

bp = Blueprint("admin_extra", __name__, url_prefix="/admin")


def _super(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        u = g.get("user")
        if not u:
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        if u.get("role") != "SUPER_ADMIN":
            abort(403)
        return fn(*a, **k)
    return wrapper


def _int(v, default, lo=0, hi=10 ** 9):
    try:
        n = int(re.sub(r"[\s.,]", "", str(v or "")))
    except ValueError:
        return default
    return n if lo <= n <= hi else default


def _txt(name, n=300):
    return (request.form.get(name) or "").strip()[:n]


def _load():
    try:
        return P._config(fresh=True) or {}
    except Exception:
        return {}


def _write(payload):
    """Enregistre dans app_config (ligne 'main'), comme l'application mobile."""
    if A.db.mode != "supabase" or A.db.client is None:
        raise RuntimeError("Les reglages ne sont enregistres que sur la base Supabase.")
    t = A.db.client.table("app_config")
    res = A.db._safe_execute(A.db.client.table("app_config").select("id").eq("id", "main").limit(1))
    if res.data:
        A.db._safe_execute(t.update(payload).eq("id", "main"))
    else:
        A.db._safe_execute(A.db.client.table("app_config").insert(dict(payload, id="main")))
    P._cfg_cache.update(t=0, v=None)


@bp.get("/reglages")
@_super
def settings():
    c = _load()
    pm = c.get("payment_methods") or {}
    offers = {k: P.offer(k) for k in ("boost", "pub", "pro")}
    return render_template("admin_settings.html", c=c, pm=pm, offers=offers, mode_ok=A.db.mode == "supabase")


@bp.post("/reglages")
@_super
def settings_save():
    c = _load()
    plans = c.get("plans") or {}
    if isinstance(plans, str):
        plans = {}
    plans = dict(plans)
    for kind, key, dflt_days in (("boost", "BOOST", 7), ("pub", "PUB", 0), ("pro", "PRO", 30)):
        d = P.DEFAULTS[kind]
        price = _int(request.form.get(f"price_{kind}"), d["price"], 100, 1_000_000)
        days = _int(request.form.get(f"days_{kind}"), d["days"], 0, 400) if kind != "pub" else 0
        if kind != "pub" and days < 1:
            days = d["days"]
        plans[key] = dict(plans.get(key) or {}, price=price, duration_days=days)
    mon = request.form.get("enable_monetization") == "on"
    payload = {
        "enable_monetization": mon, "enable_payments": mon,
        "enable_boost_only": request.form.get("enable_boost_only") == "on",
        "maintenance_mode": request.form.get("maintenance_mode") == "on",
        "maintenance_message": _txt("maintenance_message"),
        "latest_version": _txt("latest_version", 20) or "1.0.0",
        "version_code": _int(request.form.get("version_code"), 100, 1, 10 ** 6),
        "min_required_version": _txt("min_required_version", 20) or "1.0.0",
        "min_required_code": _int(request.form.get("min_required_code"), 100, 1, 10 ** 6),
        "changelog": _txt("changelog", 600), "update_message": _txt("update_message"),
        "force_update_message": _txt("force_update_message"),
        "apk_url": _txt("apk_url", 500), "download_url": _txt("download_url", 500),
        "payment_methods": {"mtn_number": _txt("mtn_number", 30), "orange_number": _txt("orange_number", 30), "whatsapp": _txt("whatsapp", 30)},
        "plans": plans, "updated_at": datetime.now().isoformat(),
    }
    for k in ("apk_url", "download_url"):
        if payload[k] and not payload[k].startswith(("https://", "http://", "/")):
            flash("Les liens doivent commencer par https://", "error")
            return redirect(url_for("admin_extra.settings"))
    try:
        _write(payload)
        flash("Réglages enregistrés : " + ("mode payant ACTIVÉ." if mon and not payload["enable_boost_only"] else "mode gratuit."), "ok")
    except Exception as exc:
        print(f"[ADMIN] reglages : {exc!r}")
        flash("Enregistrement impossible : " + str(exc)[:120], "error")
    return redirect(url_for("admin_extra.settings"))


@bp.get("/stockage")
@_super
def storage():
    try:
        stats = A.db.get_database_stats()
    except Exception as exc:
        print(f"[ADMIN] stats : {exc!r}")
        stats = {}
    return render_template("admin_storage.html", stats=stats)


@bp.post("/stockage/<action>")
@_super
def storage_action(action):
    try:
        if action == "orphelines":
            n = A.db.cleanup_orphan_photos()
            flash(f"{n} photo(s) orpheline(s) supprimée(s).", "ok")
        elif action == "anciennes":
            r = A.db.cleanup_old_data()
            flash(f"Nettoyé : {r.get('notifications', 0)} notification(s), {r.get('otps', 0)} code(s), {r.get('biens_inactifs', 0)} annonce(s) inactive(s).", "ok")
        elif action == "tout":
            r = A.db.optimize_storage()
            flash(f"Optimisation terminée : {r.get('orphan_deleted', 0)} photo(s) orpheline(s), espace gagné {r.get('saved_mb', 0)} Mo.", "ok")
        else:
            abort(404)
    except Exception as exc:
        print(f"[ADMIN] stockage : {exc!r}")
        flash("Opération impossible pour le moment.", "error")
    return redirect(url_for("admin_extra.storage"))


def init_admin_extra(app):
    app.register_blueprint(bp)

    def default_password():
        try:
            return bool(g.get("user") and g.user.get("role") == "SUPER_ADMIN" and A.db.admin_uses_default_password())
        except Exception:
            return False
    app.jinja_env.globals["admin_default_password"] = default_password
