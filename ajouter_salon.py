#!/usr/bin/env python3
"""IMMOBILE web - COMPLEMENT : nombre de salons + animation plus visible du bouton "Creer un compte".
A lancer depuis la racine du projet (celui qui contient webapp/app.py), APRES ajouter_cuisine.py :
    python3 ajouter_salon.py            applique
    python3 ajouter_salon.py --annuler  restaure
"""
import os, shutil, sys, time
FILES = ["webapp/app.py", "webapp/templates/publish.html", "webapp/templates/detail.html",
         "webapp/templates/_macros.html", "webapp/templates/base.html", "webapp/templates/login.html",
         "webapp/static/style.css"]

def rd(p):
    with open(p, encoding="utf-8", newline="") as f: raw = f.read()
    return "\r\n" in raw, raw.replace("\r\n", "\n")
def wr(p, crlf, t):
    with open(p, "w", encoding="utf-8", newline="") as f: f.write(t.replace("\n", "\r\n") if crlf else t)

for f in FILES:
    if not os.path.isfile(f): sys.exit("ERREUR : %s introuvable (lancez depuis la racine du projet)." % f)
if "--annuler" in sys.argv:
    b = sorted(d for d in os.listdir(".") if d.startswith(".sauvegarde_salon_"))
    if not b: sys.exit("Aucune sauvegarde.")
    for f in FILES: shutil.copy2(os.path.join(b[-1], f.replace("/", "__")), f)
    sys.exit("OK : restaure depuis " + b[-1])
S = {f: rd(f) for f in FILES}
if 'name="salons"' in S["webapp/templates/publish.html"][1]:
    sys.exit("Deja applique : rien a faire.")
if "kitchen_label" not in S["webapp/app.py"][1]:
    sys.exit("Lancez d'abord ajouter_cuisine.py.")

CSS = '''
/* complement : animation du bouton Creer un compte (plus visible) */
@keyframes cta-breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.07)}}
@keyframes cta-ring{0%{box-shadow:0 0 0 0 rgba(15,107,63,.7)}70%{box-shadow:0 0 0 14px rgba(15,107,63,0)}100%{box-shadow:0 0 0 0 rgba(15,107,63,0)}}
.cta-anim{animation:cta-ring 1.8s ease-out infinite,cta-breathe 1.8s ease-in-out infinite!important}
.cta-link{display:inline-block;padding:8px 16px;border-radius:12px;background:var(--g);color:#fff!important;font-weight:700;text-decoration:none!important}
@media (prefers-reduced-motion:reduce){.cta-anim{animation:none!important}}
'''
E = [
 ("webapp/app.py", '        sdb = None if cat == "TERRAIN" else to_int(form.get("salles_de_bain"), 0, 99)\n',
  '        sdb = None if cat == "TERRAIN" else to_int(form.get("salles_de_bain"), 0, 99)\n        sal = None if cat == "TERRAIN" else to_int(form.get("salons"), 0, 99)\n'),
 ("webapp/app.py", '"salles_de_bain": sdb,\n', '"salles_de_bain": sdb, "salons": sal,\n'),
 ("webapp/templates/publish.html", '''<label>Salles de bain<input type="text" inputmode="numeric" name="salles_de_bain" value="{{ f.get('salles_de_bain','') }}"></label>''',
  '''<label>Salles de bain<input type="text" inputmode="numeric" name="salles_de_bain" value="{{ f.get('salles_de_bain','') }}"></label>
        <label>Salons<input type="text" inputmode="numeric" name="salons" value="{{ f.get('salons','') }}"></label>'''),
 ("webapp/templates/detail.html", '''<span>Salles de bain</span></div>{% endif %}''',
  '''<span>Salles de bain</span></div>{% endif %}
      {% if b.salons is not none and b.salons != '' %}<div>{{ icon('sofa', 20) }}<b>{{ b.salons }}</b><span>Salons</span></div>{% endif %}'''),
 ("webapp/templates/_macros.html", '''{% if b.salles_de_bain %}<span>{{ icon('bath', 14) }} {{ b.salles_de_bain }}</span>{% endif %}''',
  '''{% if b.salles_de_bain %}<span>{{ icon('bath', 14) }} {{ b.salles_de_bain }}</span>{% endif %}
      {% if b.salons %}<span>{{ icon('sofa', 14) }} {{ b.salons }}</span>{% endif %}'''),
 ("webapp/templates/_macros.html", "{%- elif name == 'kitchen' %}",
  "{%- elif name == 'sofa' %}<path d=\"M5 11V8a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v3\"/><path d=\"M3 13a2 2 0 0 1 4 0v2h10v-2a2 2 0 0 1 4 0v5H3z\"/><path d=\"M5 18v2M19 18v2\"/>\n{%- elif name == 'kitchen' %}"),
 ("webapp/templates/base.html", 'btn btn-primary btn-sm hide-xs cta-anim', 'btn btn-primary btn-sm cta-anim'),
 ("webapp/templates/login.html", '''<a href="{{ url_for('register', next=next) }}">Créer un compte</a>''',
  '''<a class="cta-link cta-anim" href="{{ url_for('register', next=next) }}">Créer un compte</a>'''),
]
err = [f" - {r}: {t.strip()[:50]}" for r, t, n in E if S[r][1].count(t) != 1]
if err: sys.exit("ECHEC, rien modifie :\n" + "\n".join(err))
bk = ".sauvegarde_salon_" + time.strftime("%Y%m%d_%H%M%S"); i = 1
while os.path.exists(bk): i += 1; bk += "_%d" % i
os.makedirs(bk)
for f in FILES: shutil.copy2(f, os.path.join(bk, f.replace("/", "__")))
for r, t, n in E: S[r] = (S[r][0], S[r][1].replace(t, n, 1))
c, t = S["webapp/static/style.css"]; S["webapp/static/style.css"] = (c, t.rstrip("\n") + "\n" + CSS)
for f in FILES: wr(f, *S[f])
print("OK : salons ajoutes (formulaire, fiche, cartes) + animation renforcee (sauvegarde %s)" % bk)
print("Relancez le serveur puis Ctrl+F5.")
