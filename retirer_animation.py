#!/usr/bin/env python3
"""IMMOBILE web : retire le bouton "Creer un compte" de l'en-tete (a cote de "Se connecter")
et supprime l'animation des boutons "Creer un compte". Racine du projet (celle qui contient webapp/).
    python3 retirer_animation.py            applique
    python3 retirer_animation.py --annuler  restaure
"""
import os, shutil, sys, time, re
FILES = ["webapp/templates/base.html", "webapp/templates/index.html", "webapp/templates/login.html"]
def rd(p):
    with open(p, encoding="utf-8", newline="") as f: raw = f.read()
    return "\r\n" in raw, raw.replace("\r\n", "\n")
def wr(p, c, t):
    with open(p, "w", encoding="utf-8", newline="") as f: f.write(t.replace("\n", "\r\n") if c else t)
for f in FILES:
    if not os.path.isfile(f): sys.exit("ERREUR : %s introuvable (lancez depuis la racine du projet)." % f)
if "--annuler" in sys.argv:
    b = sorted(d for d in os.listdir(".") if d.startswith(".sauvegarde_anim_"))
    if not b: sys.exit("Aucune sauvegarde.")
    for f in FILES: shutil.copy2(os.path.join(b[-1], f.replace("/", "__")), f)
    sys.exit("OK : restaure depuis " + b[-1])
S = {f: rd(f) for f in FILES}
new = {}
c, t = S[FILES[0]]
t2 = re.sub(r'[ \t]*<a class="btn btn-primary btn-sm[^"]*" href="\{\{ url_for\(\'register\'\) \}\}">Créer un compte</a>\n', '', t)
new[FILES[0]] = t2
c, t = S[FILES[1]]; new[FILES[1]] = t.replace("btn btn-primary btn-sm cta-anim", "btn btn-primary btn-sm")
c, t = S[FILES[2]]; new[FILES[2]] = t.replace('<a class="cta-link cta-anim" href=', '<a href=')
if all(new[f] == S[f][1] for f in FILES): sys.exit("Deja applique : rien a faire.")
bk = ".sauvegarde_anim_" + time.strftime("%Y%m%d_%H%M%S"); i = 1
while os.path.exists(bk): i += 1; bk += "_%d" % i
os.makedirs(bk)
for f in FILES: shutil.copy2(f, os.path.join(bk, f.replace("/", "__")))
for f in FILES: wr(f, S[f][0], new[f])
print("OK : bouton retire de l'en-tete, animations supprimees (sauvegarde %s)" % bk)
print("Relancez le serveur puis Ctrl+F5.")
