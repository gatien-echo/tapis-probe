"""Cumul de distance : continuité, redémarrage de la console, reprise en cours de séance."""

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

m.FICHIER_ETAT = os.path.join(tempfile.mkdtemp(), "etat-tapis.json")

# 1) séance normale, sans coupure : 0 → 92 m
m.CUMUL = {"serie": None, "total_m": 0, "derniere_m": None, "session": 0, "adresse": None}
for d in (0, 10, 50, 92):
    total = m.maj_cumul(d)
assert total == 92, total
print(f"1. séance complète de 92 m          → {total} m")

# 2) coupure Bluetooth en cours de séance : la distance continue, pas de doublon
total = m.maj_cumul(150)
assert total == 150, total
print(f"2. reprise à 150 m (même séance)    → {total} m")

# 3) la console redémarre et affiche déjà 1,1 km au moment de la connexion
m.CUMUL["total_m"] = 114000          # 114 km déjà au compteur
m.CUMUL["derniere_m"] = 98200        # dernière valeur vue avant le redémarrage
total = m.maj_cumul(1100)            # la console affiche 1,1 km après son reboot
assert total == 115100, total
print(f"3. 114 km + 1,1 km déjà courus      → {total / 1000:.2f} km")

# 4) puis la séance continue normalement
total = m.maj_cumul(1500)
assert total == 115500, total
print(f"4. puis 1,5 km sur la console       → {total / 1000:.2f} km")

# 5) redémarrage du PC : on relit le fichier, rien ne bouge
m.sauver_cumul(force=True)
recharge = m.charger_cumul()
assert recharge["total_m"] == 115500, recharge
assert recharge["derniere_m"] == 1500, recharge
print(f"5. après redémarrage du PC          → {recharge['total_m'] / 1000:.2f} km")

# 6) un saut négatif minuscule (bruit) ne doit pas créer de faux segment
m.CUMUL = recharge
total = m.maj_cumul(1495)
assert total == 115500, total
print(f"6. micro-variation de -5 m ignorée  → {total / 1000:.2f} km")

print("\nCumul correct : reprise en cours de séance comptée, sans double comptage.")
