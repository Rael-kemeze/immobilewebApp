#!/usr/bin/env python3
"""IMMOBILE - version web : cuisine, bouton "Voir les details", bouton "Creer un compte" anime.

A lancer depuis la RACINE du projet (celui qui contient webapp/app.py) :
    python3 ajouter_cuisine.py             applique
    python3 ajouter_cuisine.py --annuler   restaure l'etat precedent

1. Formulaire de publication / modification : cases a cocher "Cuisine interne", "Cuisine externe",
   "Pas de cuisine" (interne + externe = les deux), comme dans l'application mobile.
   Memes champs enregistres que sur mobile (cuisine_interne, cuisine_externe, cuisines, nb_cuisines,
   cuisine_type) : une annonce publiee sur le web s'affiche donc correctement dans l'application, et inversement.
2. La cuisine s'affiche dans la fiche de l'annonce et en petite pastille sur les cartes.
3. Chaque carte d'annonce a un bouton "Voir les details".
4. Les boutons "Creer un compte" sont animes (impulsion + reflet ; desactive si l'appareil demande moins d'animations).
"""
import os, shutil, sys, time

ROOT = "."
FILES = ["webapp/app.py", "webapp/templates/publish.html", "webapp/templates/detail.html",
         "webapp/templates/_macros.html", "webapp/templates/index.html", "webapp/templates/base.html",
         "webapp/static/app.js", "webapp/static/style.css"]
MARK = "kitchen_label"


def rd(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as f:
        raw = f.read()
    return "\r\n" in raw, raw.replace("\r\n", "\n")


def wr(rel, crlf, text):
    with open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as f:
        f.write(text.replace("\n", "\r\n") if crlf else text)


for f in FILES:
    if not os.path.isfile(os.path.join(ROOT, f)):
        sys.exit("ERREUR : %s introuvable. Lancez ce script depuis la racine du projet (celui qui contient webapp/app.py)." % f)

if "--annuler" in sys.argv:
    bks = sorted(d for d in os.listdir(ROOT) if d.startswith(".sauvegarde_cuisine_"))
    if not bks:
        sys.exit("Aucune sauvegarde trouvee.")
    for f in FILES:
        shutil.copy2(os.path.join(ROOT, bks[-1], f.replace("/", "__")), os.path.join(ROOT, f))
    print("OK : restaure depuis " + bks[-1])
    sys.exit(0)

state = {f: rd(f) for f in FILES}
if MARK in state["webapp/app.py"][1]:
    print("Deja applique : rien a faire.")
    sys.exit(0)

PY_HELPERS = '''# --- cuisine (interne / externe / aucune) : memes champs que l'application mobile ---------
KITCHEN_KINDS = ("MAISON", "STUDIO", "CHAMBRE")


def _truthy(v) -> bool:
    if v is True:
        return True
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "t", "yes", "interne", "externe")
    return False


def _kitchen_kind(b: dict):
    """'both' | 'interne' | 'externe' | 'none' | None (aucune information enregistree)."""
    i, e = _truthy(b.get("cuisine_interne")), _truthy(b.get("cuisine_externe"))
    if i and e:
        return "both"
    if i:
        return "interne"
    if e:
        return "externe"
    for key in ("cuisines", "nb_cuisines"):
        v = b.get(key)
        if v is not None and str(v).strip() != "":
            try:
                if int(float(v)) == 0:
                    return "none"
            except (TypeError, ValueError):
                pass
    return None


def kitchen_label(b: dict):
    """Libelles de cuisine pour les pages ({'label','short'}) ou None (terrain / pas d'information)."""
    if (b.get("categorie") or "") not in KITCHEN_KINDS:
        return None
    kind = _kitchen_kind(b)
    table = {"both": ("Interne + externe", "Int. + ext."), "interne": ("Interne", "Interne"),
             "externe": ("Externe", "Externe"), "none": ("Aucune", "Sans cuisine")}
    if kind in table:
        return {"label": table[kind][0], "short": table[kind][1]}
    ctype = str(b.get("cuisine_type") or b.get("type_cuisine") or "").strip()
    if ctype:
        return {"label": ctype, "short": ctype}
    for key in ("cuisines", "nb_cuisines"):
        try:
            if int(float(b.get(key))) > 0:
                return {"label": "Oui", "short": "Cuisine"}
        except (TypeError, ValueError):
            pass
    return None


def _kitchen_checked(form, bien) -> set:
    """Cases a cocher au chargement du formulaire."""
    if request.method == "POST":
        getter = getattr(form, "getlist", None)
        return set(getter("cuisine")) if getter else set()
    if bien:
        kind = _kitchen_kind(bien)
        return {"both": {"interne", "externe"}, "interne": {"interne"}, "externe": {"externe"},
                "none": {"none"}}.get(kind, {"interne"})
    return {"interne"}


def _kitchen_fields(form, cat):
    """(champs a enregistrer, erreur) pour la cuisine."""
    if cat not in KITCHEN_KINDS:
        return {}, None
    getter = getattr(form, "getlist", None)
    picked = set(getter("cuisine")) if getter else set()
    interne, externe = "interne" in picked, "externe" in picked
    if not (interne or externe):
        if "none" in picked:
            return {"cuisines": 0, "nb_cuisines": 0, "cuisine_type": "",
                    "cuisine_interne": False, "cuisine_externe": False}, None
        return None, "Précisez la cuisine : interne, externe, les deux ou pas de cuisine."
    ctype = "Int + Ext" if (interne and externe) else ("Interne" if interne else "Externe")
    return {"cuisine_interne": interne, "cuisine_externe": externe, "cuisines": 1, "nb_cuisines": 1,
            "cuisine_type": ctype}, None


app.jinja_env.globals["kitchen_label"] = kitchen_label


'''

CSS = '''
/* cuisine + bouton details + bouton "Creer un compte" anime (ajouter_cuisine.py) */
.kitchen{display:flex;flex-direction:column;gap:6px}.kitchen .lbl{font-weight:600;font-size:.9rem}
.card-detail{margin-top:8px;width:100%}
@keyframes cta-pulse{0%{box-shadow:0 0 0 0 rgba(15,107,63,.55)}70%{box-shadow:0 0 0 12px rgba(15,107,63,0)}100%{box-shadow:0 0 0 0 rgba(15,107,63,0)}}
@keyframes cta-shine{0%{transform:translateX(-130%) skewX(-20deg)}55%,100%{transform:translateX(330%) skewX(-20deg)}}
.cta-anim{position:relative;overflow:hidden;animation:cta-pulse 2.2s ease-out infinite}
.cta-anim::after{content:"";position:absolute;top:0;bottom:0;left:0;width:35%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.5),transparent);transform:translateX(-130%) skewX(-20deg);animation:cta-shine 3.2s ease-in-out infinite;pointer-events:none}
.cta-anim:hover,.cta-anim:focus-visible{animation-play-state:paused}
@media (prefers-reduced-motion:reduce){.cta-anim,.cta-anim::after{animation:none}}
'''

JS_OLD = '''$$("input[name=categorie]", form).forEach(function (r) { r.addEventListener("change", syncRooms); }); syncRooms();'''
JS_NEW = JS_OLD + '''
    var kit = $("[data-kitchen]", form);
    function syncKitchen() {
      var c = $("input[name=categorie]:checked", form), off = !!(c && c.value === "TERRAIN");
      kit.hidden = off; $$("input", kit).forEach(function (i) { i.disabled = off; });
    }
    if (kit) {
      $$("input[name=cuisine]", kit).forEach(function (i) {
        i.addEventListener("change", function () {
          if (!i.checked) return;
          $$("input[name=cuisine]", kit).forEach(function (o) {
            if (o !== i && (i.value === "none" || o.value === "none")) o.checked = false;
          });
        });
      });
      $$("input[name=categorie]", form).forEach(function (r) { r.addEventListener("change", syncKitchen); });
      syncKitchen();
    }'''

HTML_KITCHEN = '''
      <div class="kitchen" data-kitchen>
        {% set ks = kitchen|default([]) %}
        <span class="lbl">Cuisine</span>
        <div class="checks">
          <label class="check"><input type="checkbox" name="cuisine" value="interne" {{ 'checked' if 'interne' in ks }}> Cuisine interne</label>
          <label class="check"><input type="checkbox" name="cuisine" value="externe" {{ 'checked' if 'externe' in ks }}> Cuisine externe</label>
          <label class="check"><input type="checkbox" name="cuisine" value="none" {{ 'checked' if 'none' in ks }}> Pas de cuisine</label>
        </div>
        <small class="muted">Cochez « interne » et « externe » si le bien a les deux.</small>
      </div>'''

# (fichier, ancien, nouveau)  : chaque ancien doit exister EXACTEMENT une fois
EDITS = [
 ("webapp/app.py", '@app.context_processor\ndef _ctx():', PY_HELPERS + '@app.context_processor\ndef _ctx():'),
 ("webapp/app.py", '"cat_labels": CATEGORY_LABELS,', '"cat_labels": CATEGORY_LABELS, "kitchen_label": kitchen_label,'),
 ("webapp/app.py", '    return {\n        "titre": titre, "type_bien": C.build_type_bien(tr, cat)',
  '    kitchen, kitchen_err = _kitchen_fields(form, cat)\n    if kitchen_err:\n        return None, kitchen_err\n    return {\n        "titre": titre, "type_bien": C.build_type_bien(tr, cat)'),
 ("webapp/app.py", '"salles_de_bain": sdb,\n    }, None', '"salles_de_bain": sdb,\n        **kitchen,\n    }, None'),
 ("webapp/app.py", 'return {"f": src, "bien": bien,', 'return {"f": src, "bien": bien, "kitchen": _kitchen_checked(form, bien),'),
 ("webapp/templates/publish.html", '''<label>Superficie (m²)<input type="text" inputmode="numeric" name="superficie" value="{{ f.get('superficie','') }}"></label>
      </div>''', '''<label>Superficie (m²)<input type="text" inputmode="numeric" name="superficie" value="{{ f.get('superficie','') }}"></label>
      </div>''' + HTML_KITCHEN),
 ("webapp/templates/detail.html", '''{% if b.superficie %}<div>{{ icon('ruler', 20) }}<b>{{ b.superficie }} m²</b><span>Superficie</span></div>{% endif %}''',
  '''{% if b.superficie %}<div>{{ icon('ruler', 20) }}<b>{{ b.superficie }} m²</b><span>Superficie</span></div>{% endif %}
      {% set kl = kitchen_label(b) %}{% if kl %}<div>{{ icon('kitchen', 20) }}<b>{{ kl.label }}</b><span>Cuisine</span></div>{% endif %}'''),
 ("webapp/templates/_macros.html", '''{%- elif name == 'chevron' %}<path d="M6 9l6 6 6-6"/>''',
  '''{%- elif name == 'chevron' %}<path d="M6 9l6 6 6-6"/>
{%- elif name == 'kitchen' %}<path d="M4 10h16v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M2 10h20M8 7V5M12 7V3M16 7V5"/>
{%- elif name == 'arrow' %}<path d="M5 12h14M13 6l6 6-6 6"/>'''),
 ("webapp/templates/_macros.html", '''{% if b.superficie %}<span>{{ icon('ruler', 14) }} {{ b.superficie }} m²</span>{% endif %}
    </div>''', '''{% if b.superficie %}<span>{{ icon('ruler', 14) }} {{ b.superficie }} m²</span>{% endif %}
      {% set kl = kitchen_label(b) %}{% if kl %}<span>{{ icon('kitchen', 14) }} {{ kl.short }}</span>{% endif %}
    </div>
    <a class="btn btn-ghost btn-sm card-detail" href="{{ url_for('detail', bien_id=b.id) }}">Voir les détails {{ icon('arrow', 14) }}</a>'''),
 ("webapp/templates/index.html", '''<a class="btn btn-primary btn-sm" href="{{ url_for('register') }}">Créer un compte</a>''',
  '''<a class="btn btn-primary btn-sm cta-anim" href="{{ url_for('register') }}">Créer un compte</a>'''),
 ("webapp/templates/base.html", '''<a class="btn btn-primary btn-sm hide-xs" href="{{ url_for('register') }}">Créer un compte</a>''',
  '''<a class="btn btn-primary btn-sm hide-xs cta-anim" href="{{ url_for('register') }}">Créer un compte</a>'''),
 ("webapp/static/app.js", JS_OLD, JS_NEW),
]

errors = []
for rel, old, new in EDITS:
    n = state[rel][1].count(old)
    if n != 1:
        errors.append(" - %s : %d occurrence(s) de « %s... » au lieu de 1" % (rel, n, old.strip().splitlines()[0][:60]))
if errors:
    print("ECHEC : RIEN n'a ete modifie :\n" + "\n".join(errors))
    print("Envoyez-moi ce message : votre version des fichiers a change depuis la mienne.")
    sys.exit(1)

bk = ".sauvegarde_cuisine_" + time.strftime("%Y%m%d_%H%M%S")
n = 1
while os.path.exists(os.path.join(ROOT, bk)):
    n += 1
    bk = ".sauvegarde_cuisine_%s_%d" % (time.strftime("%Y%m%d_%H%M%S"), n)
os.makedirs(os.path.join(ROOT, bk))
for f in FILES:
    shutil.copy2(os.path.join(ROOT, f), os.path.join(ROOT, bk, f.replace("/", "__")))

for rel, old, new in EDITS:
    crlf, text = state[rel]
    state[rel] = (crlf, text.replace(old, new, 1))
crlf, text = state["webapp/static/style.css"]
state["webapp/static/style.css"] = (crlf, text.rstrip("\n") + "\n" + CSS)
for rel in FILES:
    wr(rel, *state[rel])

print("OK : version web mise a jour (sauvegarde dans %s)." % bk)
print("  - formulaire : cases Cuisine interne / externe / pas de cuisine")
print("  - fiche et cartes : cuisine affichee, bouton « Voir les details »")
print("  - boutons « Creer un compte » animes")
print("Relancez le serveur web (python webapp/run.py) puis Ctrl+F5 dans le navigateur.")
