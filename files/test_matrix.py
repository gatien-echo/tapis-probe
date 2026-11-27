"""Rejoue la capture essai.csv dans le décodeur Matrix et vérifie les valeurs."""

import importlib.util
import sys
import types

# bleak et websockets ne sont pas nécessaires pour le décodage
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

CHEMIN = "/home/gatien/.hermes/cache/documents/doc_d833db9d9997_essai.csv"

resultats = []
for ligne in open(CHEMIN, encoding="utf-8"):
    ligne = ligne.strip()
    if not ligne or ";" not in ligne:
        continue
    t, octets = ligne.split(";", 1)
    data = bytes(int(x, 16) for x in octets.split())
    assert m.est_trame_matrix(data), "trame non reconnue comme Matrix"
    resultats.append(m.parse_treadmill(data))

print(f"{len(resultats)} trames décodées")
print("première :", resultats[0])
print("palier 5 km/h :", resultats[30])
print("fin        :", resultats[-1])

# vérifications
vitesses = [r["speed_kmh"] for r in resultats]
assert 4.9 <= max(vitesses) <= 5.1 or 9.9 <= max(vitesses) <= 10.1, max(vitesses)
assert abs(resultats[-1]["speed_kmh"] - 10.0) < 0.01, resultats[-1]
assert resultats[-1]["distance_m"] == 92, resultats[-1]["distance_m"]
assert abs(resultats[-1]["elapsed_s"] - 66) <= 1, resultats[-1]["elapsed_s"]

palier5 = [r for r in resultats if abs(r["speed_kmh"] - 5.0) < 0.01]
assert len(palier5) >= 5, f"palier 5 km/h non retrouvé ({len(palier5)} trames)"
assert all(4.99 < r["speed_kmh"] < 5.01 for r in palier5), "vitesse instable sur le palier"

print("\nTout est cohérent : vitesse, distance et durée correspondent à la capture.")
