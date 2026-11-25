#!/usr/bin/env python3
"""IMMOBILE web : conditions de location (avance en mois + caution en mois), comme l'application mobile.
A lancer depuis la racine du projet (celle qui contient webapp/app.py), APRES ajouter_cuisine.py :
    python3 ajouter_location.py            applique
    python3 ajouter_location.py --annuler  restaure
Champs enregistres (identiques au mobile) : avance_mois, avance, caution_mois, caution.
Visibles seulement pour les annonces "A louer" ; pour une vente ils valent 0.
"""
import os, shutil, sys, time
FILES = ["webapp/app.py", "webapp/templates/publish.html", "webapp/templates/detail.html",
         "webapp/static/app.js", "webapp/static/style.css"]
def rd(p):
    with open(p, encoding="utf-8", newline="") as f: raw = f.read()
    return "\r\n" in raw, raw.replace("\r\n", "\n")
def wr(p, c, t):
    with open(p, "w", encoding="utf-8", newline="") as f: f.write(t.replace("\n", "\r\n") if c else t)
for f in FILES:
    if not os.path.isfile(f): sys.exit("ERREUR : %s introuvable (lancez depuis la racine du projet)." % f)
if "--annuler" in sys.argv:
    b = sorted(d for d in os.listdir(".") if d.startswith(".sauvegarde_location_"))
    if not b: sys.exit("Aucune sauvegarde.")
    for f in FILES: shutil.copy2(os.path.join(b[-1], f.replace("/", "__")), f)
    sys.exit("OK : restaure depuis " + b[-1])
S = {f: rd(f) for f in FILES}
if "_rent_fields" in S["webapp/app.py"][1]: sys.exit("Deja applique : rien a faire.")
if "kitchen_label" not in S["webapp/app.py"][1]: sys.exit("Lancez d'abord ajouter_cuisine.py.")

PY = '''def _rent_fields(form, tr):
    """Avance et caution en mois (location uniquement), memes champs que le mobile."""
    if tr != "LOCATION":
        return {"avance_mois": 0, "avance": 0, "caution_mois": 0, "caution": 0}
    def pick(name, allowed, default):
        try:
            v = int(str(form.get(name) or default).strip())
        except ValueError:
            v = default
        return v if v in allowed else default
    av = pick("avance_mois", (0, 1, 2, 3, 6, 8, 10, 12), 3)
    ca = pick("caution_mois", (0, 1, 2, 3), 1)
    return {"avance_mois": av, "avance": av, "caution_mois": ca, "caution": ca}


app.jinja_env.globals["kitchen_label"] = kitchen_label
'''
HTML = '''      </div>
      <div class="rent-box" data-rent>
        {% set av = (f.get('avance_mois') or f.get('avance') or ('' if bien else '3'))|string %}
        {% set ca = (f.get('caution_mois') or f.get('caution') or ('' if bien else '1'))|string %}
        <span class="lbl">Conditions de location</span>
        <div class="grid2">
          <label>Avance loyer
            <select name="avance_mois">
              <option value="0" {{ 'selected' if av == '0' }}>Pas d'avance</option>
              {% for n in (1, 2, 3, 6, 8, 10, 12) %}<option value="{{ n }}" {{ 'selected' if av == n|string }}>{{ n }} mois</option>{% endfor %}
            </select></label>
          <label>Caution
            <select name="caution_mois">
              <option value="0" {{ 'selected' if ca == '0' }}>Pas de caution</option>
              {% for n in (1, 2, 3) %}<option value="{{ n }}" {{ 'selected' if ca == n|string }}>{{ n }} mois</option>{% endfor %}
            </select></label>
        </div>
      </div>
      {{ geo('country_code','''
JS = '''    var rent = $("[data-rent]", form);
    function syncRent() {
      var t = $("input[name=transaction]:checked", form), on = !!(t && t.value === "LOCATION");
      rent.hidden = !on; $$("select", rent).forEach(function (s) { s.disabled = !on; });
    }
    if (rent) {
      $$("input[name=transaction]", form).forEach(function (r) { r.addEventListener("change", syncRent); });
      syncRent();
    }
    var kit = $("[data-kitchen]", form);'''
DET = '''    <div class="price big">{{ price_text(b) }}{% if b.prix_discutable and not b.prix_sur_place %} <small>· discutable</small>{% endif %}</div>
    {% if b.transaction == 'LOCATION' %}{% set av = b.avance_mois if b.avance_mois is not none else b.avance %}{% set ca = b.caution_mois if b.caution_mois is not none else b.caution %}
    {% if av is not none or ca is not none %}<p class="rent-info"><span>Avance : <b>{{ (av|string ~ ' mois') if av else 'aucune' }}</b></span><span>Caution : <b>{{ (ca|string ~ ' mois') if ca else 'aucune' }}</b></span></p>{% endif %}{% endif %}'''
CSS = '''
/* conditions de location (ajouter_location.py) */
.rent-box{background:#E6F2EB;border-radius:14px;padding:12px;display:flex;flex-direction:column;gap:8px}.rent-box[hidden]{display:none}.rent-box .lbl{font-weight:600;font-size:.9rem;color:var(--g)}
.rent-info{display:flex;gap:16px;flex-wrap:wrap;margin:6px 0 0;font-size:.95rem}
'''
E = [
 ("webapp/app.py", 'app.jinja_env.globals["kitchen_label"] = kitchen_label\n', PY),
 ("webapp/app.py", '        **kitchen,\n    }, None', '        **kitchen,\n        **_rent_fields(form, tr),\n    }, None'),
 ("webapp/templates/publish.html", '''</label>
      </div>
      {{ geo('country_code',''', None),
 ("webapp/templates/detail.html", '''    <div class="price big">{{ price_text(b) }}{% if b.prix_discutable and not b.prix_sur_place %} <small>· discutable</small>{% endif %}</div>''', DET),
 ("webapp/static/app.js", '    var kit = $("[data-kitchen]", form);', JS),
]
# publish.html : l'ancre commence par "</label>" de la case "sur place"
old = '''Prix communiqué sur place</label>
      </div>
      {{ geo('country_code','''
E[2] = ("webapp/templates/publish.html", old, 'Prix communiqué sur place</label>\n' + HTML)
err = [" - %s : %d occurrence(s) de « %s »" % (r, S[r][1].count(o), o.strip()[:50]) for r, o, n in E if S[r][1].count(o) != 1]
if err: sys.exit("ECHEC, rien modifie :\n" + "\n".join(err) + "\nEnvoyez-moi ce message.")
bk = ".sauvegarde_location_" + time.strftime("%Y%m%d_%H%M%S"); i = 1
while os.path.exists(bk): i += 1; bk += "_%d" % i
os.makedirs(bk)
for f in FILES: shutil.copy2(f, os.path.join(bk, f.replace("/", "__")))
for r, o, n in E: S[r] = (S[r][0], S[r][1].replace(o, n, 1))
c, t = S["webapp/static/style.css"]; S["webapp/static/style.css"] = (c, t.rstrip("\n") + "\n" + CSS)
for f in FILES: wr(f, *S[f])
print("OK : avance et caution ajoutees (sauvegarde %s)" % bk)
print("Relancez le serveur puis Ctrl+F5.")
