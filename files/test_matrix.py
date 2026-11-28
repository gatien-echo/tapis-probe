"""Décodeur Matrix : vérification sur trois trames réelles d'une capture.

Les trames sont intégrées ici pour que le test reste valable même sans le fichier
d'origine : repos, palier à 5 km/h, palier à 10 km/h.
"""

import importlib.util
import sys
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

TRAMES = [
    # repos : 0,80 km/h, 0 m, compteur à 1
    "9e 1f 50 00 50 00 00 00 00 00 00 ff 7f 00 00 00 00 00 00 63 00 02 00 01 01 00 07 07 ff 7f 17 00",
    # palier 5 km/h : 500 centièmes, 13 m, compteur à 30
    "9e 1f f4 01 aa 00 0d 00 00 00 00 ff 7f 00 00 00 00 01 00 f1 00 04 00 03 1e 00 ea 06 ff 7f 39 00",
    # palier 10 km/h : 1000 centièmes, 92 m, compteur à 67
    "9e 1f e8 03 f4 01 5c 00 00 00 00 ff 7f 00 00 00 00 06 00 ef 02 0d 00 0b 43 00 c5 06 ff 7f b2 00",
]

resultats = []
for hexa in TRAMES:
    data = bytes(int(x, 16) for x in hexa.split())
    assert len(data) == 32
    assert m.est_trame_matrix(data), "trame non reconnue comme Matrix"
    resultats.append(m.parse_treadmill(data))

for r in resultats:
    print(" ", r)

assert resultats[0]["speed_kmh"] == 0.80, resultats[0]
assert resultats[0]["distance_m"] == 0, resultats[0]
assert resultats[0]["elapsed_s"] == 0, resultats[0]

assert resultats[1]["speed_kmh"] == 5.00, resultats[1]
assert resultats[1]["distance_m"] == 13, resultats[1]
assert resultats[1]["elapsed_s"] == 29, resultats[1]

assert resultats[2]["speed_kmh"] == 10.00, resultats[2]
assert resultats[2]["distance_m"] == 92, resultats[2]
assert resultats[2]["elapsed_s"] == 66, resultats[2]

# une trame FTMS standard ne doit pas être prise pour du Matrix
ftms = bytes.fromhex("0c00" + "e200") + bytes(10)
assert not m.est_trame_matrix(ftms), "confusion avec une trame standard"

print("\nVitesse, distance et durée conformes à la capture ; FTMS standard intact.")
