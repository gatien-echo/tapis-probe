"""Import du script avec des modules factices, pour vérifier qu'il ne casse pas
au chargement ni à l'analyse des arguments (bleak absent sur cette machine)."""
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

spec = importlib.util.spec_from_file_location("m", "/home/gatien/repos/tapis-probe/files/ble_ftms.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

assert hasattr(m, "cibler"), "fonction cibler manquante"
assert hasattr(m, "scan_diff"), "fonction scan_diff manquante"
assert hasattr(m, "sonde_appareils"), "fonction sonde_appareils manquante"
assert m.DIS_CHAMPS, "table DIS vide"

# le parseur doit toujours fonctionner
import struct
# bit0 = 1 : pas de vitesse instantanée dans cette trame
flags = (1 << 0) | (1 << 2) | (1 << 10)
data = struct.pack("<H", flags) + bytes([0xE2, 0x09, 0x00]) + struct.pack("<H", 600)
r = m.parse_treadmill(data)
assert r["distance_m"] == 2530 and r["elapsed_s"] == 600, r

print("script chargé, fonctions présentes, parseur OK :", r)
