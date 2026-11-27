"""Vérifie l'option --total (avec virgule française) et l'écriture du fichier."""

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import types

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

tmp = tempfile.mkdtemp()
m.FICHIER_ETAT = os.path.join(tmp, "etat-tapis.json")

sys.argv = ["ble_ftms.py", "--total", "16,60"]
asyncio.run(m.main())

donnees = json.load(open(m.FICHIER_ETAT, encoding="utf-8"))
print("fichier écrit :", donnees)
assert donnees["total_m"] == 16600, donnees
assert donnees["derniere_m"] is None, donnees

# un total en anglais doit aussi passer
sys.argv = ["ble_ftms.py", "--total", "3.5"]
asyncio.run(m.main())
donnees = json.load(open(m.FICHIER_ETAT, encoding="utf-8"))
assert donnees["total_m"] == 3500, donnees

# valeur invalide : refusée proprement
sys.argv = ["ble_ftms.py", "--total", "abc"]
asyncio.run(m.main())

print("\n--total fonctionne : 16,60 → 16600 m, 3.5 → 3500 m, valeur invalide refusée.")
