"""Vérifie le serveur de réglage du cumul (127.0.0.1:8898)."""

import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import urllib.error
import urllib.request

bleak = types.ModuleType("bleak")
bleak.BleakClient = object
bleak.BleakScanner = object
sys.modules["bleak"] = bleak
websockets = types.ModuleType("websockets")
websockets.serve = lambda *a, **k: None
sys.modules["websockets"] = websockets

spec = importlib.util.spec_from_file_location(
    "m", "/home/gatien/repos/tapis-probe/files/ble_ftms.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

m.FICHIER_ETAT = os.path.join(tempfile.mkdtemp(), "etat-tapis.json")
m.CUMUL = {"serie": None, "total_m": 0, "derniere_m": None, "session": 0, "adresse": None}

m.demarrer_controle(8898)
time.sleep(0.6)


def lire(chemin):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:8898{chemin}", timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:      # 400 attendu sur valeur invalide
        return e.code, e.read().decode()


code, corps = lire("/")
assert code == 200 and "Cumul de distance" in corps, corps[:80]
print("page de réglage servie")

code, corps = lire("/total?km=16,6")
donnees = json.loads(corps)
assert donnees["ok"] and donnees["total_m"] == 16600, donnees
print("réglage à chaud :", donnees)

code, corps = lire("/etat")
etat = json.loads(corps)
assert etat["total_m"] == 16600, etat
print("état relu :", etat)

assert m.CUMUL["total_m"] == 16600
assert m.etat["distance_total_m"] == 16600, "l'overlay ne serait pas mis à jour"

code, corps = lire("/total?km=abc")
assert code == 400 and json.loads(corps)["ok"] is False, (code, corps)
print("valeur invalide refusée proprement")

print("\nLe cumul se règle à chaud, sans couper la connexion Bluetooth.")
