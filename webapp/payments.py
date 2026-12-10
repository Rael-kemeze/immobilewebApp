"""Paiements Notch Pay (webapp/payments.py) - Boost, annonce supplementaire, abonnement Pro (Mobile Money).

Branche sur l'API securisee (webapp/api.py).  Routes :
  GET|POST /api/v1/payments/config        public : paiements actifs ? prix du Boost
  POST /api/v1/payments/init              connecte : cree le paiement et envoie la demande sur le telephone
  GET|POST /api/v1/payments/<ref>/status  connecte (proprietaire) : etat du paiement
  POST /api/v1/payments/webhook           Notch Pay : confirmation (signature HMAC SHA-256 verifiee)

Regles de securite :
  * le montant et la duree viennent du SERVEUR (jamais de l'application) ;
  * 3 types d'achat : "boost" (7 j, par annonce), "pub" (1 annonce de plus, 1 credit), "pro" (30 j illimite) ;
    "pub" et "pro" ne sont ouverts que si le MODE PAYANT est actif dans l'espace admin ;
  * la limite de publication est verifiee ICI (publish_check), pas seulement dans l'application ;
  * cle NOTCHPAY_PUBLIC_KEY presente => Boost propose (independant du mode payant de l'admin)
    (les paiements deja lances sont quand meme traites, pour ne jamais perdre un paiement reel) ;
  * un Boost n'est applique QUE si Notch Pay confirme, par appel direct a son API, un paiement "complete"
    avec le bon montant, la bonne devise et notre reference ; application une seule fois (colonne applied).

Variables d'environnement (Vercel) : NOTCHPAY_PUBLIC_KEY, NOTCHPAY_HASH_KEY  (+ NOTCHPAY_BASE facultatif).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from flask import Blueprint, request

from webapp import api as A

bp = Blueprint("payments", __name__, url_prefix="/api/v1/payments")

CURRENCY = "XAF"
DEFAULT_BOOST = {"price": 1000, "days": 7}
DEFAULTS = {"boost": {"price": 1000, "days": 7}, "pub": {"price": 1000, "days": 0}, "pro": {"price": 5000, "days": 30}}
PLAN_KEYS = {"boost": "BOOST", "pub": "PUB", "pro": "PRO"}
PREFIX = {"boost": "IMB", "pub": "PUB", "pro": "PRO"}
FREE_LISTINGS = 3
METHODS = {"mtn": "cm.mtn", "orange": "cm.orange"}
DONE_STATES = ("COMPLETE", "FAILED", "CANCELED", "EXPIRED")
_cfg_cache = {"t": 0.0, "v": None}


def _base():
    return os.getenv("NOTCHPAY_BASE", "https://api.notchpay.co").rstrip("/")


def _now():
    return datetime.now(timezone.utc)


def _iso(d):
    return d.isoformat()


# ------------------------------------------------------------------ configuration distante
def _config(fresh=False):
    """Ligne 'main' de app_config (cache 20 s)."""
    if not fresh and _cfg_cache["v"] is not None and time.time() - _cfg_cache["t"] < 20:
        return _cfg_cache["v"]
    cfg = {}
    try:
        if A.db.mode == "supabase" and A.db.client is not None:
            res = A.db._safe_execute(A.db.client.table("app_config").select("*").eq("id", "main").limit(1))
            if res.data:
                cfg = res.data[0]
    except Exception as exc:
        print(f"[PAY] config illisible : {exc!r}")
        cfg = {}
    _cfg_cache.update(t=time.time(), v=cfg)
    return cfg


def payments_enabled() -> bool:
    """Le Boost est TOUJOURS propose des que la cle Notch Pay est configuree sur le serveur
    (NOTCHPAY_PUBLIC_KEY). Il ne depend pas du "mode payant" de l'espace admin.
    Pour le couper : retirer la variable NOTCHPAY_PUBLIC_KEY dans Vercel."""
    return bool(os.getenv("NOTCHPAY_PUBLIC_KEY", "").strip())


def monetized() -> bool:
    """MODE PAYANT (espace admin) : limite de 3 annonces gratuites + achats. 'Mode Boost seulement' = pas de limite."""
    c = _config()
    return bool((c.get("enable_monetization") or c.get("enable_payments")) and not c.get("enable_boost_only"))


def offer(kind: str) -> dict:
    d = DEFAULTS[kind]
    plans = _config().get("plans") or {}
    if isinstance(plans, str):
        try:
            plans = json.loads(plans)
        except ValueError:
            plans = {}
    p = plans.get(PLAN_KEYS[kind]) or {}
    try:
        price = int(p.get("price", d["price"]))
        days = int(p.get("duration_days", d["days"]))
    except (TypeError, ValueError):
        return dict(d)
    if price < 100 or days < 0 or days > 400 or (kind != "pub" and days < 1):
        return dict(d)
    return {"price": price, "days": days}


def boost_offer() -> dict:
    return offer("boost")


def kind_of(row) -> str:
    ref = str(row.get("reference") or "")
    return {"PUB": "pub", "PRO": "pro"}.get(ref[:3], "boost")


# ------------------------------------------------------------------ HTTP vers Notch Pay
class NotchError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}")
        self.status, self.body = status, body


def _http(method, path, payload=None, timeout=20):
    key = os.getenv("NOTCHPAY_PUBLIC_KEY", "").strip()
    if not key:
        raise A.ApiError(503, "PAY_CONFIG", "Paiement indisponible pour le moment")
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(_base() + path, data=data, method=method,
                                 headers={"Authorization": key, "Accept": "application/json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            body = {}
        raise NotchError(e.code, body)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise NotchError(0, {"message": str(e)})


# ------------------------------------------------------------------ outils
def _msisdn(phone):
    """6XXXXXXXX / 2376XXXXXXXX / +2376XXXXXXXX  ->  +2376XXXXXXXX (ou None)."""
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("237") and len(d) == 12:
        d = d[3:]
    if len(d) == 9 and d.startswith("6"):
        return "+237" + d
    return None


def _table():
    if A.db.mode != "supabase" or A.db.client is None:
        raise A.ApiError(503, "PAY_CONFIG", "Paiement indisponible pour le moment")
    return A.db.client.table("payments")


def _row(ref):
    res = A.db._safe_execute(_table().select("*").eq("reference", ref).limit(1))
    return res.data[0] if res.data else None


def _row_by_any(candidates):
    for c in candidates:
        if not c:
            continue
        for col in ("reference", "provider_ref"):
            res = A.db._safe_execute(_table().select("*").eq(col, str(c)).limit(1))
            if res.data:
                return res.data[0]
    return None


def _update(row_id, patch):
    patch = dict(patch, updated_at=_iso(_now()))
    A.db._safe_execute(_table().update(patch).eq("id", row_id))


def _public(row):
    return {"reference": row["reference"], "kind": kind_of(row), "status": row.get("status"), "applied": bool(row.get("applied")),
            "amount": row.get("amount"), "bien_id": row.get("bien_id"), "pay_url": row.get("pay_url")}


# ------------------------------------------------------------------ application des achats
def _users():
    return A.db.client.table("users")


def _fresh_user(uid):
    res = A.db._safe_execute(_users().select("*").eq("id", str(uid)).limit(1))
    return res.data[0] if res.data else None


def _parse(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def pro_active(user) -> bool:
    exp = _parse((user or {}).get("plan_expires_at"))
    return bool(user and str(user.get("plan") or "").upper() == "PRO" and exp and exp > _now())


def _change_credits(uid, delta):
    """+/- credits avec verrou optimiste (deux paiements en meme temps ne s'ecrasent pas). Retourne True si fait."""
    for _ in range(5):
        u = _fresh_user(uid)
        if not u:
            return False
        cur = int(u.get("credits") or 0)
        if cur + delta < 0:
            return False
        r = A.db._safe_execute(_users().update({"credits": cur + delta}).eq("id", str(uid)).eq("credits", cur))
        if r.data:
            A._forget(uid)
            return True
    return False


def claim_credit(user) -> bool:
    return _change_credits(user["id"], -1)


def refund_credit(user) -> None:
    _change_credits(user["id"], +1)


def publish_check(user) -> str:
    """Verifie le droit de publier une annonce de plus. Retourne 'free', 'pro' ou 'credit'.
    Leve ApiError(402) si l'utilisateur doit payer. Sans effet tant que le mode payant n'est pas actif."""
    if not user or not monetized() or A.is_admin(user):
        return "free"
    try:
        u = _fresh_user(user["id"]) or user
        if pro_active(u):
            return "pro"
        n = len(A.db._safe_execute(A.db.client.table("biens").select("id").eq("user_id", str(user["id"]))).data or [])
    except Exception as exc:
        print(f"[PAY] publish_check : {exc!r}")
        return "free"                                   # en cas de panne on ne bloque pas les publications
    if n < FREE_LISTINGS:
        return "free"
    if int(u.get("credits") or 0) > 0:
        return "credit"
    o_pub, o_pro = offer("pub"), offer("pro")
    raise A.ApiError(402, "PAYMENT_REQUIRED",
                     f"Limite gratuite atteinte ({FREE_LISTINGS} annonces). Achetez une annonce ({o_pub['price']} FCFA) "
                     f"ou passez Pro ({o_pro['price']} FCFA par mois).")


def publish_begin(user) -> str:
    """A appeler juste avant de creer une annonce. Retourne 'free' | 'pro' | 'credit' (credit deja retire).
    Leve ApiError(402) si l'utilisateur doit payer. En cas d'echec de creation : refund_credit(user) si 'credit'."""
    mode = publish_check(user)
    if mode == "credit" and not claim_credit(user):
        raise A.ApiError(402, "PAYMENT_REQUIRED", "Aucune annonce disponible : achetez une annonce ou passez Pro.")
    return mode


def _grant_boost(row):
    days = int(row.get("plan_days") or 0)
    bien = A.db.get_bien(row["bien_id"]) if row.get("bien_id") else None
    if not bien or days < 1:
        raise ValueError("annonce ou duree introuvable")
    start = _now()
    cur = _parse(bien.get("boost_until"))
    if cur and cur > start:
        start = cur                                     # un Boost en cours est prolonge, pas ecrase
    until = start + timedelta(days=days)
    A.db._safe_execute(A.db.client.table("biens").update(
        {"boost_until": _iso(until), "boost_days": days}).eq("id", row["bien_id"]))
    try:
        A.db.invalidate_cache("biens")
    except Exception:
        pass
    print(f"[PAY] Boost applique : annonce {row['bien_id']} jusqu'au {until.date()} (paiement {row['reference']})")


def _grant_pub(row):
    if not _change_credits(row["user_id"], +1):
        raise ValueError("credit de publication non ajoute")
    print(f"[PAY] +1 annonce pour l'utilisateur {row['user_id']} (paiement {row['reference']})")


def _grant_pro(row):
    days = int(row.get("plan_days") or 0)
    u = _fresh_user(row["user_id"])
    if not u or days < 1:
        raise ValueError("utilisateur ou duree introuvable")
    start, cur = _now(), _parse(u.get("plan_expires_at"))
    if cur and cur > start and str(u.get("plan") or "").upper() == "PRO":
        start = cur                                     # renouvellement : on ajoute a la fin de l'abonnement
    until = start + timedelta(days=days)
    A.db._safe_execute(_users().update({"plan": "PRO", "plan_expires_at": _iso(until)}).eq("id", str(row["user_id"])))
    A._forget(row["user_id"])
    print(f"[PAY] Pro actif pour {row['user_id']} jusqu'au {until.date()} (paiement {row['reference']})")


def _apply_payment(row):
    """Applique l'achat UNE seule fois. Retourne True si applique maintenant."""
    claim = A.db._safe_execute(
        _table().update({"applied": True, "status": "COMPLETE", "error": None, "updated_at": _iso(_now())})
        .eq("id", row["id"]).eq("applied", False))
    if not claim.data:
        return False                                   # deja applique (webhook + verification en meme temps)
    try:
        {"boost": _grant_boost, "pub": _grant_pub, "pro": _grant_pro}[kind_of(row)](row)
        return True
    except Exception as exc:
        # on rend la main : le webhook suivant (ou la verification) retentera
        A.db._safe_execute(_table().update({"applied": False, "status": "PROCESSING", "error": str(exc)[:300],
                                            "updated_at": _iso(_now())}).eq("id", row["id"]))
        raise


def _verify_and_apply(row):
    """Interroge Notch Pay et agit. Retourne l'etat final connu."""
    if row.get("applied"):
        return "COMPLETE"
    ref = row.get("provider_ref") or row["reference"]
    try:
        out = _http("GET", f"/payments/{ref}")
    except NotchError as e:
        if e.status in (404, 422):
            return row.get("status") or "PENDING"
        raise
    tx = out.get("transaction") or out
    status = str(tx.get("status") or "").lower()
    if status in ("complete", "completed", "success", "successful"):
        merchant = str(tx.get("merchant_reference") or tx.get("reference") or "")
        ok_ref = merchant in (row["reference"], row.get("provider_ref")) or not merchant
        try:
            amount_ok = int(float(tx.get("amount"))) == int(float(row.get("amount")))
        except (TypeError, ValueError):
            amount_ok = False
        cur_ok = str(tx.get("currency") or CURRENCY).upper() == CURRENCY
        if not (ok_ref and amount_ok and cur_ok):
            _update(row["id"], {"status": "REVIEW", "error": "montant, devise ou reference different de la demande"})
            print(f"[PAY] paiement {row['reference']} a verifier a la main : {tx!r}")
            return "REVIEW"
        _apply_payment(row)
        return "COMPLETE"
    if status in ("failed", "canceled", "cancelled", "expired", "rejected"):
        _update(row["id"], {"status": "FAILED" if status in ("failed", "rejected") else status.upper()[:9],
                            "error": str(tx.get("last_trial_error") or tx.get("message") or "")[:300] or None})
        return "FAILED"
    if status == "processing" and row.get("status") != "PROCESSING":
        _update(row["id"], {"status": "PROCESSING"})          # jamais de retour en arriere vers PENDING
        return "PROCESSING"
    return row.get("status") or "PENDING"


# ------------------------------------------------------------------ routes
def config_payload():
    o = {k: offer(k) for k in DEFAULTS}
    return {"ok": True, "enabled": payments_enabled(), "currency": CURRENCY, "monetized": monetized(),
            "free_listings": FREE_LISTINGS, "boost": o["boost"], "pub": o["pub"], "pro": o["pro"],
            "price": o["boost"]["price"], "days": o["boost"]["days"], "methods": ["mtn", "orange"]}


@bp.route("/config", methods=["GET", "POST"])
def pay_config():
    try:
        return A._reply(config_payload())
    except Exception as exc:
        print(f"[PAY] config : {exc!r}")
        return A._reply({"ok": True, "enabled": False})


def _start_payment(user, body):
    """Cree le paiement et envoie la demande sur le telephone. Retourne le dict de reponse."""
    A._enforce(f"pay-init:{user['id']}", 8, 3600)
    A._enforce(f"pay-init-ip:{A._ip()}", 30, 3600)
    if not isinstance(body, dict):
        raise A.ApiError(400, "BAD_ARGS", "Requete invalide")
    if not payments_enabled():
        raise A.ApiError(403, "PAYMENTS_DISABLED", "Les paiements ne sont pas encore disponibles.")
    kind = str(body.get("kind") or "boost").lower()
    if kind not in DEFAULTS:
        raise A.ApiError(400, "BAD_ARGS", "Achat inconnu")
    if kind in ("pub", "pro") and not monetized():
        raise A.ApiError(403, "NOT_OPEN", "Cet achat n'est pas encore ouvert : tout est gratuit pour le moment.")
    method = str(body.get("method") or "").lower()
    if method not in METHODS:
        raise A.ApiError(400, "BAD_ARGS", "Choisissez MTN ou Orange")
    phone = _msisdn(body.get("phone"))
    if not phone:
        raise A.ApiError(400, "BAD_PHONE", "Numero Mobile Money invalide (9 chiffres, commence par 6)")
    bien = None
    if kind == "boost":
        bien = A.db.get_bien(str(body.get("bien_id") or ""))
        if not bien:
            raise A.ApiError(404, "NOT_FOUND", "Annonce introuvable")
        if str(bien.get("user_id")) != str(user["id"]):
            raise A.ApiError(403, "FORBIDDEN", "Seul le proprietaire peut booster son annonce")
        if not bien.get("is_active"):
            raise A.ApiError(400, "NOT_ACTIVE", "Seule une annonce validee peut etre boostee")
    offer = globals()["offer"](kind)
    ref = PREFIX[kind] + "-" + uuid.uuid4().hex[:18].upper()
    desc = {"boost": lambda: f"Boost {offer['days']} jours - {str(bien.get('titre') or '')[:60]}",
            "pub": lambda: "IMMOBILE - 1 annonce supplementaire",
            "pro": lambda: f"IMMOBILE - abonnement Pro {offer['days']} jours"}[kind]()
    row = {"reference": ref, "user_id": str(user["id"]), "bien_id": str(bien["id"]) if bien else None,
           "country_code": user.get("country_code") or "CM", "plan_days": offer["days"],
           "amount": offer["price"], "currency": "FCFA", "currency_iso": CURRENCY,
           "provider": "notchpay", "method": method, "phone": phone, "description": desc,
           "customer_name": str(user.get("username") or "")[:80], "customer_email": user.get("email"),
           "status": "PENDING", "applied": False}
    A.db._safe_execute(_table().insert(row))
    customer = {"name": row["customer_name"] or "Client IMMOBILE", "phone": phone}
    if user.get("email"):
        customer["email"] = user["email"]
    try:
        out = _http("POST", "/payments", {"amount": offer["price"], "currency": CURRENCY, "description": desc,
                                          "reference": ref, "customer": customer,
                                          "locked_currency": CURRENCY, "locked_country": "CM",
                                          "locked_channel": METHODS[method]})
    except NotchError as e:
        created = _row(ref)
        _update(created["id"], {"status": "FAILED", "error": f"init {e.status}: {e.body}"[:300]})
        print(f"[PAY] init refuse : {e.status} {e.body!r}")
        raise A.ApiError(502, "PAY_PROVIDER", "Le service de paiement ne repond pas. Reessayez.")
    tx = out.get("transaction") or {}
    provider_ref = tx.get("reference")
    pay_url = out.get("authorization_url")
    created = _row(ref)
    _update(created["id"], {"provider_ref": provider_ref, "pay_url": pay_url})
    direct, state = False, "PENDING"
    if provider_ref:
        for data in ({"phone": phone}, {"account_number": phone}):
            try:
                _http("POST", f"/payments/{provider_ref}", {"channel": METHODS[method], "data": data})
                direct, state = True, "PROCESSING"
                break
            except NotchError as e:
                print(f"[PAY] paiement direct refuse ({list(data)[0]}) : {e.status} {e.body!r}")
                if e.status not in (400, 422):
                    break
        if direct:
            _update(created["id"], {"status": "PROCESSING"})
    return {"ok": True, "reference": ref, "kind": kind, "status": state, "direct": direct,
            "pay_url": None if direct else pay_url, "amount": offer["price"], "currency": CURRENCY}


def _payment_state(user, ref):
    A._enforce(f"pay-status:{user['id']}", 120, 600)
    row = _row(ref)
    if not row or not (str(row.get("user_id")) == str(user["id"]) or A.is_admin(user)):
        raise A.ApiError(404, "NOT_FOUND", "Paiement introuvable")
    if row.get("status") not in DONE_STATES and not row.get("applied"):
        if not A.limited(f"pay-verify:{ref}", 20, 600):
            try:
                _verify_and_apply(row)
            except NotchError as e:
                print(f"[PAY] verification impossible : {e.status} {e.body!r}")
            row = _row(ref) or row
    boost_until = None
    if row.get("applied") and row.get("bien_id"):
        b = A.db.get_bien(row["bien_id"]) or {}
        boost_until = b.get("boost_until")
    out = _public(row)
    if row.get("applied") and kind_of(row) != "boost":
        try:
            u = _fresh_user(row["user_id"]) or {}
            out["credits"], out["plan_expires_at"] = int(u.get("credits") or 0), u.get("plan_expires_at")
        except Exception:
            pass
    out["boost_until"] = boost_until
    out["error"] = None if row.get("status") != "FAILED" else "Paiement non abouti"
    return {"ok": True, **out}


@bp.post("/init")
def pay_init():
    try:
        user = A._need_user(A._current_user())
        return A._reply(_start_payment(user, request.get_json(silent=True)))
    except A.ApiError as e:
        return A._fail(e.status, e.code, e.message)
    except Exception as exc:
        print(f"[PAY] erreur init : {exc!r}")
        return A._fail(500, "SERVER", "Paiement impossible pour le moment")


@bp.route("/<ref>/status", methods=["GET", "POST"])
def pay_status(ref):
    try:
        user = A._need_user(A._current_user())
        return A._reply(_payment_state(user, ref))
    except A.ApiError as e:
        return A._fail(e.status, e.code, e.message)
    except Exception as exc:
        print(f"[PAY] erreur status : {exc!r}")
        return A._fail(500, "SERVER", "Verification impossible pour le moment")


def _signature_ok(raw: bytes, header: str) -> bool:
    key = os.getenv("NOTCHPAY_HASH_KEY", "").strip()
    if not key or not header:
        return False
    want = hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header.strip().lower())


def _candidates(obj):
    """Toutes les references plausibles trouvees dans le message (le format exact importe peu :
    on retrouve NOTRE paiement, puis on le reverifie aupres de Notch Pay)."""
    found = []

    def walk(o, depth=0):
        if depth > 4:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("reference", "merchant_reference", "trxref") and isinstance(v, (str, int)):
                    found.append(str(v))
                elif isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:10]:
                walk(v, depth + 1)
    walk(obj)
    return found


@bp.post("/webhook")
def pay_webhook():
    raw = request.get_data()
    if not _signature_ok(raw, request.headers.get("x-notch-signature", "")):
        print("[PAY] webhook refuse : signature invalide")
        return A._fail(401, "BAD_SIGNATURE", "Signature invalide")
    try:
        body = json.loads(raw.decode("utf-8", "replace"))
        row = _row_by_any(_candidates(body))
        if not row:
            return A._reply({"ok": True, "ignored": True})        # evenement qui ne nous concerne pas
        if row.get("applied"):
            return A._reply({"ok": True, "already": True})
        _verify_and_apply(row)
        return A._reply({"ok": True})
    except NotchError as e:
        print(f"[PAY] webhook : verification impossible {e.status} {e.body!r}")
        return A._fail(500, "RETRY", "Reessayez")                 # Notch Pay renverra le message
    except Exception as exc:
        print(f"[PAY] webhook erreur : {exc!r}")
        return A._fail(500, "RETRY", "Reessayez")


# ------------------------------------------------------------------ application WEB (session + cookie, memes regles)
web_bp = Blueprint("boost_web", __name__, url_prefix="/boost")


def _web_user():
    from flask import g
    u = g.get("user")
    if not u:
        raise A.ApiError(401, "AUTH", "Connectez-vous pour continuer.")
    return u


@web_bp.get("/config")
def web_config():
    try:
        return A._reply(config_payload())
    except Exception:
        return A._reply({"ok": True, "enabled": False})


@web_bp.post("/init")
def web_init():
    try:
        return A._reply(_start_payment(_web_user(), request.get_json(silent=True)))
    except A.ApiError as e:
        return A._fail(e.status, e.code, e.message)
    except Exception as exc:
        print(f"[PAY] erreur init web : {exc!r}")
        return A._fail(500, "SERVER", "Paiement impossible pour le moment")


@web_bp.get("/status/<ref>")
def web_status(ref):
    try:
        return A._reply(_payment_state(_web_user(), ref))
    except A.ApiError as e:
        return A._fail(e.status, e.code, e.message)
    except Exception as exc:
        print(f"[PAY] erreur status web : {exc!r}")
        return A._fail(500, "SERVER", "Verification impossible pour le moment")


def boost_until_date(b):
    """Date de fin du Boost en cours (datetime) ou None."""
    v = (b or {}).get("boost_until")
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d if d > _now() else None
    except ValueError:
        return None


def init_payments(app):
    app.register_blueprint(bp)
    app.register_blueprint(web_bp)
    app.jinja_env.globals["boost_enabled"] = payments_enabled
    app.jinja_env.globals["boost_offer"] = boost_offer
    app.jinja_env.globals["pay_config"] = config_payload
    app.jinja_env.globals["pro_active"] = pro_active
    app.jinja_env.globals["boost_until_date"] = boost_until_date
