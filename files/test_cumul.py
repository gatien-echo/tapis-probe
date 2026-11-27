"""Vérifie le cumul de distance : continuité, remise à zéro de la console, persistance."""

import importlib.util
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

# fichier d'état isolé
tmp = tempfile.mkdtemp()
m.FICHIER_ETAT = os.path.join(tmp, "etat-tapis.json")
m.CUMUL = {"serie": None, "total_m": 0, "derniere_m": None, "session": 0}

# 1) séance normale : 0 → 92 m
for d in (0, 10, 50, 92):
    total = m.maj_cumul(d)
assert total == 92, total
print(f"1. séance de 92 m            → total {total} m")

# 2) la console redémarre et repart de zéro : rien ne doit être ajouté
total = m.maj_cumul(0)
assert total == 92, total
print(f"2. remise à zéro de la console → total {total} m (inchangé)")

# 3) deuxième séance : 0 → 50 m doit s'ajouter
for d in (5, 25, 50):
    total = m.maj_cumul(d)
assert total == 142, total
print(f"3. séance de 50 m            → total {total} m")

# 4) coupure du PC : on recharge l'état depuis le disque
m.sauver_cumul(force=True)
recharge = m.charger_cumul()
assert recharge["total_m"] == 142, recharge
assert recharge["derniere_m"] == 50, recharge
print(f"4. après redémarrage du PC   → total {recharge['total_m']} m")

# 5) reprise en cours de séance : la distance continue de grimper
m.CUMUL = recharge
total = m.maj_cumul(80)
assert total == 172, total
print(f"5. reprise à 80 m            → total {total} m")

print("\nCumul correct dans les cinq cas : continuité, remise à zéro, redémarrage.")
