#!/usr/bin/env python3
"""ble_ftms.py — Lit un tapis de course en Bluetooth (FTMS) et publie les données
en WebSocket pour OBS.

Le profil FTMS (Fitness Machine Service, UUID 0x1826) est une norme Bluetooth
publique : beaucoup de tapis récents l'exposent sans authentification. La
caractéristique Treadmill Data (0x2ACD) envoie des notifications 1 à 2 fois par
seconde avec la vitesse, la distance, l'inclinaison, les calories et le temps.

Usage :
    python ble_ftms.py                # scanne et se connecte au premier tapis
    python ble_ftms.py --name Matrix  # filtre sur une partie du nom
    python ble_ftms.py --list         # liste les appareils à portée

Dépendances : pip install bleak websockets

Sortie : ws://127.0.0.1:8899  (JSON, une trame par notification)
"""

import argparse
import os
import time
import asyncio
import json
import struct
import sys

from bleak import BleakClient, BleakScanner
import websockets

FTMS_SERVICE = "00001826-0000-1000-8000-00805f9b34fb"
TREADMILL_DATA = "00002acd-0000-1000-8000-00805f9b34fb"
CONTROL_POINT = "00002ad9-0000-1000-8000-00805f9b34fb"
# Device Information Service : donne le fabricant et le modèle une fois connecté,
# même quand l'appareil n'annonce aucun nom dans sa trame de scan.
DIS_SERVICE = "0000180a-0000-1000-8000-00805f9b34fb"
DIS_CHAMPS = {
    "00002a29-0000-1000-8000-00805f9b34fb": "fabricant",
    "00002a24-0000-1000-8000-00805f9b34fb": "modele",
    "00002a25-0000-1000-8000-00805f9b34fb": "numero de serie",
    "00002a27-0000-1000-8000-00805f9b34fb": "revision materielle",
    "00002a26-0000-1000-8000-00805f9b34fb": "revision firmware",
}
WS_PORT = 8899
NB_TRAMES = 0
DERNIERE_TRAME = 0.0
VERBOSE = False
CSV_CHEMIN = None
TRAME_PRECEDENTE = b""

# état partagé, remis à zéro à chaque connexion
etat = {
    "speed_kmh": 0.0,
    "distance_m": 0,
    "incline_pct": 0.0,
    "calories": 0,
    "elapsed_s": 0,
    "heart_rate": None,
    "distance_total_m": 0,
    "connected": False,
    "device": None,
    "session": 0,
}

clients = set()

# --- cumul de distance, conservé entre deux lancements ---------------------------
# La console remet sa distance à zéro quand elle redémarre (toutes les deux heures
# chez certains clubs). On suit donc les écarts pour ne jamais compter deux fois,
# et on écrit le total sur disque pour survivre à un redémarrage du PC.
FICHIER_ETAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "etat-tapis.json")


def charger_cumul():
    try:
        with open(FICHIER_ETAT, encoding="utf-8") as f:
            donnees = json.load(f)
        return {
            "serie": donnees.get("serie"),
            "total_m": int(donnees.get("total_m", 0)),
            "derniere_m": donnees.get("derniere_m"),
            "session": int(donnees.get("session", 0)),
            "adresse": donnees.get("adresse"),
        }
    except Exception:
        return {"serie": None, "total_m": 0, "derniere_m": None,
                "session": 0, "adresse": None}


CUMUL = charger_cumul()
DERNIER_SAUVEGARDE = 0.0


def sauver_cumul(force=False):
    global DERNIER_SAUVEGARDE
    maintenant = time.monotonic()
    if not force and maintenant - DERNIER_SAUVEGARDE < 2.0:
        return
    DERNIER_SAUVEGARDE = maintenant
    try:
        with open(FICHIER_ETAT, "w", encoding="utf-8") as f:
            json.dump(CUMUL, f)
    except Exception as exc:
        print(f"  (cumul non sauvegardé : {exc})", flush=True)


def maj_cumul(distance_m):
    """Ajoute uniquement l'écart positif depuis la dernière trame connue.

    Un écart négatif signifie que la console a remis son compteur à zéro : on
    reprend alors la nouvelle valeur comme point de départ, sans rien ajouter.
    """
    prec = CUMUL.get("derniere_m")
    if prec is None:
        # première connexion : ce que la console affiche déjà est du kilométrage
        # réellement parcouru, on le compte
        CUMUL["total_m"] += distance_m
        CUMUL["session"] += 1
    else:
        delta = distance_m - prec
        if delta < -20:
            # la console est repartie de zéro (redémarrage des deux heures) :
            # tout ce qu'elle affiche est du nouveau kilométrage
            CUMUL["total_m"] += distance_m
            CUMUL["session"] += 1
        elif 0 <= delta < 1000:
            # continuité, y compris après une simple coupure Bluetooth
            CUMUL["total_m"] += delta
    CUMUL["derniere_m"] = distance_m
    sauver_cumul()
    return CUMUL["total_m"]


# --- format propriétaire Matrix -------------------------------------------------
# Les consoles Matrix utilisent l'identifiant FTMS mais transportent une trame de
# 32 octets qui commence par 9e 1f. Champs identifiés sur une capture réelle
# (voir README) : vitesse en centièmes de km/h, distance en mètres, secondes.
ETAT_MATRIX = {"secondes": 0.0, "dernier_octet24": None}


def est_trame_matrix(data: bytes) -> bool:
    return len(data) == 32 and data[0] == 0x9E and data[1] == 0x1F


def parse_matrix(data: bytes) -> dict:
    vitesse = (data[2] | (data[3] << 8)) / 100.0
    distance = data[6] | (data[7] << 8)

    # l'octet 24 compte les secondes mais repasse à zéro toutes les 256 s :
    # on le suit par différence pour ne jamais perdre le compte
    v24 = data[24]
    if ETAT_MATRIX["dernier_octet24"] is not None:
        delta = (v24 - ETAT_MATRIX["dernier_octet24"]) & 0xFF
        if delta > 128:
            # le compteur est reparti de zéro : la console a redémarré
            ETAT_MATRIX["secondes"] = 0.0
        elif 0 < delta < 128:
            ETAT_MATRIX["secondes"] += delta
    ETAT_MATRIX["dernier_octet24"] = v24

    return {
        "speed_kmh": round(vitesse, 2),
        "distance_m": distance,
        "elapsed_s": int(ETAT_MATRIX["secondes"]),
    }


def parse_treadmill(data: bytes) -> dict:
    """Décode la caractéristique Treadmill Data (0x2ACD).

    Les champs présents dépendent des bits de drapeaux, et ils se suivent dans un
    ordre fixe : on avance donc un curseur plutôt que de lire à positions fixes.
    """
    # les consoles Matrix transportent leur propre trame dans 0x2ACD
    if est_trame_matrix(data):
        return parse_matrix(data)
    if len(data) < 2:
        return {}
    flags = struct.unpack_from("<H", data, 0)[0]
    i = 2
    out = {}

    def u8():
        nonlocal i
        v = data[i]
        i += 1
        return v

    def u16():
        nonlocal i
        v = struct.unpack_from("<H", data, i)[0]
        i += 2
        return v

    def s16():
        nonlocal i
        v = struct.unpack_from("<h", data, i)[0]
        i += 2
        return v

    def u24():
        nonlocal i
        v = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
        i += 3
        return v

    # bit 0 : More Data (1 = vitesse instantanée absente)
    if not flags & 0x0001:
        if i + 2 <= len(data):
            out["speed_kmh"] = round(u16() / 100.0, 2)

    # bit 1 : vitesse moyenne
    if flags & 0x0002 and i + 2 <= len(data):
        out["avg_speed_kmh"] = round(u16() / 100.0, 2)

    # bit 2 : distance totale, en mètres
    if flags & 0x0004 and i + 3 <= len(data):
        out["distance_m"] = u24()

    # bit 3 : inclinaison (0,1 %) puis angle de rampe (0,1°)
    if flags & 0x0008 and i + 4 <= len(data):
        out["incline_pct"] = round(s16() / 10.0, 1)
        out["ramp_angle_deg"] = round(s16() / 10.0, 1)

    # bit 4 : dénivelé positif puis négatif (0,1 m)
    if flags & 0x0010 and i + 4 <= len(data):
        i += 4

    # bit 5 : allure instantanée (0,1 min/km)
    if flags & 0x0020 and i + 1 <= len(data):
        v = u8()
        out["pace_raw"] = v

    # bit 6 : allure moyenne
    if flags & 0x0040 and i + 1 <= len(data):
        u8()

    # bit 7 : énergie dépensée (kcal)
    if flags & 0x0080 and i + 2 <= len(data):
        out["calories"] = u16()

    # bit 8 : fréquence cardiaque
    if flags & 0x0100 and i + 1 <= len(data):
        out["heart_rate"] = u8()

    # bit 9 : MET
    if flags & 0x0200 and i + 1 <= len(data):
        out["met"] = round(u8() / 10.0, 1)

    # bit 10 : temps écoulé (s)
    if flags & 0x0400 and i + 2 <= len(data):
        out["elapsed_s"] = u16()

    # bit 11 : temps restant
    if flags & 0x0800 and i + 2 <= len(data):
        u16()

    return out


def alloue(ws):
    clients.add(ws)


def libere(ws):
    clients.discard(ws)


async def diffuser():
    """Envoie l'état à tous les clients OBS connectés, 5 fois par seconde.
    On envoie même sans changement : l'overlay reste simple."""
    while True:
        if clients:
            message = json.dumps(etat)
            morts = []
            for ws in list(clients):
                try:
                    await ws.send(message)
                except Exception:
                    morts.append(ws)
            for ws in morts:
                clients.discard(ws)
        await asyncio.sleep(0.2)


async def traiter_controle(_handle, data: bytearray):
    """Réponse du Control Point : 0x80 = réponse, puis opcode, puis code résultat.
    0x01 = succès, 0x02 = non supporté, 0x03 = paramètre invalide, 0x04 = échec,
    0x05 = contrôle non accordé."""
    codes = {0x01: "succès", 0x02: "non supporté", 0x03: "paramètre invalide",
             0x04: "échec", 0x05: "contrôle non accordé"}
    if len(data) >= 3 and data[0] == 0x80:
        opcode, resultat = data[1], data[2]
        print(f"  Control Point → opcode 0x{opcode:02x} : {codes.get(resultat, resultat)}", flush=True)


async def traiter_notification(_handle, data: bytearray):
    global NB_TRAMES, DERNIERE_TRAME
    NB_TRAMES += 1
    DERNIERE_TRAME = asyncio.get_running_loop().time()
    if VERBOSE:
        global TRAME_PRECEDENTE
        hexa = " ".join(f"{b:02x}" for b in data)
        # octets qui ont changé depuis la trame précédente : c'est là que se
        # cachent la vitesse et la distance
        changes = []
        if TRAME_PRECEDENTE and len(TRAME_PRECEDENTE) == len(data):
            changes = [i for i in range(len(data)) if data[i] != TRAME_PRECEDENTE[i]]
        TRAME_PRECEDENTE = bytes(data)
        delta = f"  Δ {changes}" if changes else ""
        print(f"  trame #{NB_TRAMES} ({len(data)} o) : {hexa}{delta}", flush=True)
    if CSV_CHEMIN:
        import time as _t
        with open(CSV_CHEMIN, "a", encoding="utf-8") as f:
            f.write(f"{_t.time():.3f};" + " ".join(f"{b:02x}" for b in data) + "\n")
    maj = parse_treadmill(bytes(data))
    if not maj:
        return
    etat.update(maj)
    if "distance_m" in maj:
        etat["distance_total_m"] = maj_cumul(int(maj["distance_m"]))
    if etat["speed_kmh"] > 0:
        # allure en min/km, calculée depuis la vitesse (plus fiable que le champ FTMS)
        etat["pace_min_km"] = round(60.0 / etat["speed_kmh"], 2)


async def boucle_tapis(nom_filtre=None, demande_controle=False, adresse=None):
    """Scanne, se connecte, et se reconnecte en boucle si la liaison tombe."""
    while True:
        try:
            if adresse:
                # adresse imposée : on saute le scan
                print(f"Connexion directe à {adresse}…", flush=True)
                async with BleakClient(adresse, timeout=15) as client:
                    etat["connected"] = True
                    etat["device"] = adresse
                    print("Connecté. En attente des données de course.", flush=True)
                    await client.start_notify(TREADMILL_DATA, traiter_notification)
                    if demande_controle:
                        try:
                            await client.start_notify(CONTROL_POINT, traiter_controle)
                            await client.write_gatt_char(CONTROL_POINT, bytearray([0x00]), response=True)
                            print("Demande de contrôle envoyée (lecture seule).", flush=True)
                        except Exception as exc:
                            print(f"Contrôle FTMS indisponible : {exc}", flush=True)
                    while client.is_connected:
                        await asyncio.sleep(1)
                continue

            print("Scan Bluetooth…", flush=True)
            appareils = await BleakScanner.discover(timeout=8, return_adv=True)
            cible = None
            for device, adv in appareils.values():
                services = [u.lower() for u in (adv.service_uuids or [])]
                nom = device.name or ""
                if nom_filtre and nom_filtre.lower() not in nom.lower():
                    continue
                if FTMS_SERVICE in services or "treadmill" in nom.lower() or "matrix" in nom.lower():
                    cible = device
                    break
            if cible is None:
                print("Aucun tapis FTMS trouvé. Vérifie qu'il est allumé et à portée.", flush=True)
                await asyncio.sleep(5)
                continue

            print(f"Connexion à {cible.name or cible.address}…", flush=True)
            async with BleakClient(cible) as client:
                etat["connected"] = True
                etat["device"] = cible.name or cible.address
                print("Connecté. En attente des données de course.", flush=True)
                await client.start_notify(TREADMILL_DATA, traiter_notification)
                if demande_controle:
                    try:
                        await client.start_notify(CONTROL_POINT, traiter_controle)
                        # 0x00 = Request Control. Aucun ordre de mouvement n'est envoyé.
                        await client.write_gatt_char(CONTROL_POINT, bytearray([0x00]), response=True)
                        print("Demande de contrôle envoyée (lecture seule, pas de mouvement).", flush=True)
                    except Exception as exc:
                        print(f"Contrôle FTMS indisponible : {exc}", flush=True)
                while client.is_connected:
                    await asyncio.sleep(1)
        except Exception as exc:
            print(f"Liaison perdue ou erreur : {exc}", flush=True)
        finally:
            etat["connected"] = False
            etat["speed_kmh"] = 0.0
        await asyncio.sleep(3)


async def sonde_appareils():
    """Se connecte à chaque appareil à portée et regarde s'il expose FTMS.
    Indispensable quand aucun appareil n'annonce son nom."""
    appareils = await BleakScanner.discover(timeout=10, return_adv=True)
    print(f"{len(appareils)} appareil(s) à tester.\n")
    trouves = []
    for device, adv in appareils.values():
        nom = device.name or "(sans nom)"
        print(f"→ {device.address}  {nom}  rssi {adv.rssi}", flush=True)
        try:
            async with BleakClient(device, timeout=10) as client:
                services = sorted({s.uuid.lower() for s in client.services})
                ftms = any(u.startswith("00001826") for u in services)
                apercu = ", ".join(u[4:8] for u in services) or "aucun service"
                print(f"   services : {apercu}")

                # identification par le Device Information Service
                if any(u.startswith("0000180a") for u in services):
                    for uuid_carac, libelle in DIS_CHAMPS.items():
                        try:
                            brut = await client.read_gatt_char(uuid_carac)
                            valeur = brut.decode("utf-8", "replace").strip().strip("\x00")
                            if valeur:
                                print(f"   {libelle} : {valeur}")
                        except Exception:
                            pass
                print(f"   FTMS     : {'OUI' if ftms else 'non'}", flush=True)
                if ftms:
                    trouves.append((device.address, nom))
        except Exception as exc:
            print(f"   connexion impossible ({type(exc).__name__})", flush=True)
        print()
    if trouves:
        print("=" * 60)
        print("TAPIS TROUVÉ :")
        for adresse, nom in trouves:
            print(f"  {adresse}  {nom}")
            print(f"  → python ble_ftms.py --address {adresse} --control")
    else:
        print("Aucun appareil n'expose FTMS.")
        print("Vérifie que le tapis est allumé, que le Bluetooth de la console est actif,")
        print("et lance la ceinture pendant le scan.")


async def scan_diff():
    """Deux scans espacés, et on garde les adresses présentes dans les deux.

    Les téléphones et écouteurs utilisent des adresses aléatoires qui changent :
    ils disparaissent d'un scan à l'autre. Un tapis, lui, garde la même adresse.
    C'est le moyen d'identifier la machine sans connaître son nom.
    """
    print("Premier scan (10 s)…", flush=True)
    a = await BleakScanner.discover(timeout=10, return_adv=True)
    print(f"  {len(a)} appareil(s)", flush=True)
    print("Attente de 20 secondes, éteins ou éloigne ton téléphone si possible…", flush=True)
    await asyncio.sleep(20)
    print("Deuxième scan (10 s)…", flush=True)
    b = await BleakScanner.discover(timeout=10, return_adv=True)
    print(f"  {len(b)} appareil(s)\n", flush=True)

    communs = sorted(set(a.keys()) & set(b.keys()))
    print("=" * 66)
    print("APPAREILS PRÉSENTS AUX DEUX SCANS (adresse stable)")
    print("=" * 66)
    if not communs:
        print("Aucun. Tous les appareils ont changé d'adresse : ce sont des")
        print("téléphones ou des écouteurs. Le tapis n'émet rien de visible.")
        return
    for adresse in communs:
        device, adv = b[adresse]
        nom = device.name or (a[adresse][0].name) or "(sans nom)"
        services = ",".join(adv.service_uuids or []) or "-"
        ftms = FTMS_SERVICE in [u.lower() for u in (adv.service_uuids or [])]
        print(f"{adresse}  {nom:24} rssi {adv.rssi:>4}  {services}"
              f"{'   <-- FTMS' if ftms else ''}")
    print()
    print("Le plus proche de toi est celui avec le rssi le plus élevé (le moins négatif).")
    print("Pour l'interroger : python ble_ftms.py --probe")


async def espionner(adresse):
    """Affiche TOUT ce que l'appareil émet : s'abonne à chaque caractéristique
    qui le permet et imprime les octets bruts. Sert à comprendre pourquoi les
    données ne remontent pas."""
    cible = adresse.upper()
    appareils = await BleakScanner.discover(timeout=8, return_adv=True)
    device = None
    for d, _ in appareils.values():
        if d.address.upper() == cible:
            device = d
            break
    if device is None:
        print(f"{cible} absent du scan. Relance --list pour l'adresse à jour.")
        return

    print(f"Connexion à {cible}…", flush=True)
    compteur = {"n": 0}

    def journal(uuid, libelle):
        def _cb(_handle, data: bytearray):
            compteur["n"] += 1
            hexa = " ".join(f"{b:02x}" for b in data)
            print(f"  [{libelle}] {len(data):2d} octets : {hexa}", flush=True)
        return _cb

    async with BleakClient(device, timeout=25) as client:
        print("Connecté. Inventaire des caractéristiques notifiantes :\n", flush=True)
        abonnes = 0
        for service in client.services:
            for carac in service.characteristics:
                props = carac.properties
                if "notify" in props or "indicate" in props:
                    libelle = f"{carac.uuid[4:8]}"
                    try:
                        await client.start_notify(carac.uuid, journal(carac.uuid, libelle))
                        print(f"  abonné à {carac.uuid}  ({','.join(props)})", flush=True)
                        abonnes += 1
                    except Exception as exc:
                        print(f"  impossible sur {carac.uuid} : {type(exc).__name__}", flush=True)

        print(f"\n{abonnes} caractéristique(s) suivie(s).", flush=True)
        if abonnes == 0:
            print("L'appareil n'expose aucune notification : il ne peut pas envoyer de données.", flush=True)
            return
        print("Fais tourner la ceinture. Les trames arrivent ci-dessous (Ctrl+C pour arrêter).\n", flush=True)
        try:
            while client.is_connected:
                await asyncio.sleep(1)
                if compteur["n"] == 0:
                    pass
        except KeyboardInterrupt:
            pass
    print(f"\nTerminé. {compteur['n']} trame(s) reçue(s).", flush=True)


async def cibler(adresse, tentative_max=4, controle=True):
    """Se connecte à une adresse précise en la redécouvrant juste avant.

    Indispensable pour les appareils à adresse privée résolvable (55:…, 4x:… qui
    commence par 0x5/0x4...) : l'adresse change, donc il faut retrouver l'appareil
    à chaque essai et se connecter avec l'objet, jamais avec la chaîne seule.
    """
    cible = adresse.upper()
    for tentative in range(1, tentative_max + 1):
        print(f"\n--- tentative {tentative}/{tentative_max} ---", flush=True)
        print("Recherche de l'appareil…", flush=True)
        appareils = await BleakScanner.discover(timeout=8, return_adv=True)
        trouve = None
        for device, adv in appareils.values():
            if device.address.upper() == cible:
                trouve = (device, adv)
                break
        if not trouve:
            print(f"  {cible} absent du scan (adresse peut-être changée).", flush=True)
            await asyncio.sleep(2)
            continue

        device, adv = trouve
        print(f"  trouvé, rssi {adv.rssi} — connexion immédiate…", flush=True)
        try:
            async with BleakClient(device, timeout=25) as client:
                print("  CONNECTÉ", flush=True)
                services = sorted({s.uuid.lower() for s in client.services})
                print("  services :", ", ".join(u[4:8] for u in services) or "aucun")
                ftms = [u for u in services if u.startswith("00001826")]
                print("  FTMS :", "OUI" if ftms else "non", flush=True)

                # identification
                for uuid_carac, libelle in DIS_CHAMPS.items():
                    try:
                        brut = await client.read_gatt_char(uuid_carac)
                        val = brut.decode("utf-8", "replace").strip().strip("\x00")
                        if val:
                            print(f"  {libelle} : {val}")
                    except Exception:
                        pass

                if not ftms:
                    print("\n  Cet appareil est joignable mais n'expose pas FTMS.", flush=True)
                    return True

                # diagnostic de la caractéristique de données
                carac = None
                for svc in client.services:
                    for c in svc.characteristics:
                        if c.uuid.lower() == TREADMILL_DATA:
                            carac = c
                            break
                if carac is None:
                    print("  ⚠ la caractéristique Treadmill Data (2ACD) est introuvable", flush=True)
                else:
                    print(f"  caractéristique 2ACD : {','.join(carac.properties)}", flush=True)
                    if "read" in carac.properties:
                        try:
                            brut = await client.read_gatt_char(TREADMILL_DATA)
                            hexa = " ".join(f"{b:02x}" for b in brut)
                            print(f"  lecture directe : {len(brut)} o — {hexa}", flush=True)
                            maj = parse_treadmill(bytes(brut))
                            print(f"  décodé : {maj}", flush=True)
                            etat.update(maj)
                        except Exception as exc:
                            print(f"  lecture directe impossible : {type(exc).__name__}", flush=True)

                etat["connected"] = True
                etat["device"] = device.name or device.address
                await client.start_notify(TREADMILL_DATA, traiter_notification)
                print("  notifications activées sur 2ACD", flush=True)
                if controle:
                    try:
                        await client.start_notify(CONTROL_POINT, traiter_controle)
                        await client.write_gatt_char(CONTROL_POINT, bytearray([0x00]), response=True)
                        print("  Demande de contrôle envoyée (lecture seule).", flush=True)
                    except Exception as exc:
                        print(f"  Contrôle indisponible : {exc}", flush=True)

                print("\n  Flux actif. Ouvre un overlay dans OBS.", flush=True)
                print("  Fais tourner la ceinture. Ctrl+C pour arrêter.\n", flush=True)
                tours = 0
                while client.is_connected:
                    await asyncio.sleep(1)
                    tours += 1
                    if tours % 5 == 0:
                        if NB_TRAMES == 0:
                            print(f"  … connecté depuis {tours} s, aucune trame reçue", flush=True)
                        else:
                            print(f"  … {NB_TRAMES} trame(s) reçue(s), en cours", flush=True)
                print("  Déconnecté — nouvelle tentative.", flush=True)
                await asyncio.sleep(3)
                continue
        except Exception as exc:
            print(f"  échec : {type(exc).__name__} — {exc}", flush=True)
            await asyncio.sleep(2)
    return False


def demarrer_controle(port=8898):
    """Petit serveur local (127.0.0.1 uniquement) pour régler le cumul à chaud.

    Utile quand le script tourne déjà et qu'on ne veut pas perdre la connexion
    Bluetooth : on ouvre la page dans un navigateur, on saisit les kilomètres.
    """
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    import urllib.parse

    page = """<!DOCTYPE html><html lang=fr><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Cumul tapis</title><style>
body{font-family:system-ui,sans-serif;background:#090909;color:#f8f8f8;
padding:32px;max-width:520px;margin:auto}
h1{font-size:18px;letter-spacing:.1em;text-transform:uppercase;color:#bdbdbd}
input{font-size:32px;padding:10px 14px;width:200px;background:#111;color:#fff;
border:1px solid #2b2b2b;border-radius:8px}
button{font-size:18px;padding:12px 22px;background:#ff0a68;color:#fff;border:0;
border-radius:8px;font-weight:bold;cursor:pointer}
p{color:#bdbdbd;line-height:1.6} b{color:#ff0a68}
</style></head><body>
<h1>Cumul de distance</h1>
<p>Cumul actuel : <b id=actuel>—</b></p>
<form onsubmit="envoyer(event)">
<input id=km placeholder=16,60 autofocus> <button>Définir</button></form>
<p id=msg></p>
<p>La valeur est en kilomètres. L'affichage se met à jour immédiatement,
sans interrompre la lecture Bluetooth.</p>
<script>
async function rafraichir(){
  const r = await fetch('/etat'); const d = await r.json();
  document.getElementById('actuel').textContent =
    (d.total_m/1000).toFixed(2).replace('.',',') + ' km';
}
async function envoyer(e){
  e.preventDefault();
  const v = document.getElementById('km').value.replace(',', '.');
  const r = await fetch('/total?km=' + encodeURIComponent(v));
  const d = await r.json();
  document.getElementById('msg').textContent = d.ok
    ? 'Cumul fixé à ' + (d.total_m/1000).toFixed(2).replace('.',',') + ' km'
    : ('Erreur : ' + d.erreur);
  rafraichir();
}
rafraichir();
</script></body></html>"""

    class Controleur(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _repondre(self, code, corps, type_="application/json; charset=utf-8"):
            donnees = corps.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(donnees)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(donnees)

        def do_GET(self):
            chemin = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(chemin.query)
            if chemin.path in ("/", "/index.html"):
                self._repondre(200, page, "text/html; charset=utf-8")
            elif chemin.path == "/etat":
                self._repondre(200, json.dumps({
                    "total_m": CUMUL["total_m"],
                    "derniere_m": CUMUL.get("derniere_m"),
                    "serie": CUMUL.get("serie"),
                    "connected": etat.get("connected"),
                }))
            elif chemin.path == "/total":
                brut = (params.get("km") or [""])[0].replace(",", ".").strip()
                try:
                    km = float(brut)
                except ValueError:
                    self._repondre(400, json.dumps({"ok": False, "erreur": "valeur invalide"}))
                    return
                CUMUL["total_m"] = int(round(km * 1000))
                sauver_cumul(force=True)
                etat["distance_total_m"] = CUMUL["total_m"]
                print(f"  cumul fixé à {km:.2f} km depuis le navigateur", flush=True)
                self._repondre(200, json.dumps({"ok": True, "total_m": CUMUL["total_m"]}))
            else:
                self._repondre(404, json.dumps({"erreur": "inconnu"}))

    serveur = ThreadingHTTPServer(("127.0.0.1", port), Controleur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    print(f"Réglage du cumul : http://127.0.0.1:{port}", flush=True)
    return serveur


async def lire_serie(client):
    try:
        brut = await client.read_gatt_char("00002a25-0000-1000-8000-00805f9b34fb")
        return brut.decode("utf-8", "replace").strip("\x00").strip()
    except Exception:
        return None


async def auto_connect(controle=False, max_essais=6):
    """Trouve le tapis sans connaître son adresse, et se reconnecte tout seul.

    L'adresse change (privée résolvable), donc on identifie la machine par son
    numéro de série, mémorisé après la première connexion réussie. Quand
    plusieurs tapis FTMS sont à portée, seul le numéro de série permet de
    distinguer le bon : on les interroge du plus proche au plus loin.
    """
    while True:
        etat["connected"] = False
        try:
            appareils = await BleakScanner.discover(timeout=6, return_adv=True)
        except Exception as exc:
            print(f"  scan impossible : {type(exc).__name__}", flush=True)
            await asyncio.sleep(5)
            continue

        candidats = []
        for device, adv in appareils.values():
            annonce = FTMS_SERVICE in [u.lower() for u in (adv.service_uuids or [])]
            candidats.append({"device": device, "rssi": adv.rssi, "ftms": annonce})

        # pas de tri par puissance de signal : le PC n'est pas forcément près du
        # tapis. On essaie d'abord la dernière adresse qui a fonctionné, puis
        # les appareils qui annoncent FTMS, dans l'ordre du scan.
        derniere = (CUMUL.get("adresse") or "").upper()
        prioritaires = [c for c in candidats if c["device"].address.upper() == derniere]
        ftms = [c for c in candidats if c["ftms"] and c not in prioritaires]
        autres = [c for c in candidats if not c["ftms"] and c not in prioritaires]

        if prioritaires:
            print(f"  dernière adresse connue retrouvée ({derniere}) — essai direct", flush=True)
            retenus = prioritaires + ftms[:max_essais - 1]
        elif ftms:
            print(f"  {len(ftms)} appareil(s) FTMS à portée — essai dans l'ordre du scan",
                  flush=True)
            retenus = ftms[:max_essais]
        elif autres:
            print(f"  aucun appareil FTMS annoncé — essai de {min(len(autres), max_essais)} appareil(s)",
                  flush=True)
            retenus = autres[:max_essais]
        else:
            print("  aucun appareil à portée, nouvelle tentative dans 5 s", flush=True)
            await asyncio.sleep(5)
            continue

        serie_attendue = CUMUL.get("serie")
        trouve = False
        for c in retenus:
            device = c["device"]
            try:
                async with BleakClient(device, timeout=12) as client:
                    serie = await lire_serie(client)
                    if serie_attendue and serie and serie != serie_attendue:
                        print(f"  {device.address} (rssi {c['rssi']}) : série {serie} — ignoré",
                              flush=True)
                        continue
                    if serie and not serie_attendue:
                        CUMUL["serie"] = serie
                        sauver_cumul(force=True)
                        print(f"  série mémorisée : {serie}", flush=True)

                    trouve = True
                    CUMUL["adresse"] = device.address
                    sauver_cumul(force=True)
                    etat["connected"] = True
                    etat["device"] = serie or device.address
                    print(f"  CONNECTÉ à {device.address}"
                          + (f" — série {serie}" if serie else "")
                          + " — lecture en cours", flush=True)
                    await client.start_notify(TREADMILL_DATA, traiter_notification)

                    while client.is_connected:
                        await asyncio.sleep(1)
            except Exception as exc:
                if not trouve:
                    continue
                print(f"  liaison perdue ({type(exc).__name__}) — reconnexion", flush=True)

            if trouve:
                etat["connected"] = False
                print("  déconnecté, recherche dans 5 s", flush=True)
                await asyncio.sleep(5)
                break

        if not trouve:
            attendue = serie_attendue or "aucune série mémorisée"
            print(f"  tapis non trouvé sur ce cycle ({attendue}) — nouvelle tentative dans 8 s",
                  flush=True)
            await asyncio.sleep(8)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", help="filtre sur une partie du nom de l'appareil")
    parser.add_argument("--list", action="store_true", help="liste les appareils à portée")
    parser.add_argument("--diff", action="store_true",
                        help="deux scans espacés : isole les appareils à adresse stable")
    parser.add_argument("--probe", action="store_true",
                        help="se connecte à chaque appareil pour trouver celui qui expose FTMS")
    parser.add_argument("--address", help="adresse MAC à cibler directement")
    parser.add_argument("--target", help="adresse MAC à cibler avec redécouverte et tentatives")
    parser.add_argument("--oublier", action="store_true",
                        help="efface le numéro de série mémorisé (changement de tapis)")
    parser.add_argument("--total", metavar="KM",
                        help="fixe le cumul de distance en km (ex: 16,6) puis quitte")
    parser.add_argument("--serie", metavar="NUMERO",
                        help="numéro de série du tapis, pour ne jamais se tromper d'appareil")
    parser.add_argument("--auto", action="store_true",
                        help="trouve le tapis seul et se reconnecte après chaque coupure")
    parser.add_argument("--csv", metavar="CHEMIN",
                        help="enregistre chaque trame dans un fichier CSV")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="affiche chaque trame reçue en hexadécimal")
    parser.add_argument("--sniff", metavar="ADRESSE",
                        help="affiche toutes les trames envoyées par l'appareil")
    parser.add_argument("--control", action="store_true",
                        help="demande le contrôle FTMS (certaines machines n'émettent qu'après)")
    args = parser.parse_args()

    # en mode ciblé, on veut toujours voir les trames : c'est le mode diagnostic
    global VERBOSE, CSV_CHEMIN
    VERBOSE = bool(args.verbose or args.target)
    CSV_CHEMIN = args.csv

    if args.list:
        appareils = await BleakScanner.discover(timeout=10, return_adv=True)
        print(f"{len(appareils)} appareil(s)\n")
        for device, adv in appareils.values():
            services = ",".join((adv.service_uuids or [])) or "-"
            ftms = FTMS_SERVICE in [u.lower() for u in (adv.service_uuids or [])]
            alea = device.address[1] in "26AE"
            print(f"{device.address}  {(device.name or '(sans nom)'):24} rssi {adv.rssi:>4}  "
                  f"{'adresse aléatoire' if alea else 'adresse fixe   '}  {services}"
                  f"{'   <-- FTMS' if ftms else ''}")
        print("\nAstuce : le tapis a une adresse FIXE. Les adresses aléatoires sont")
        print("des téléphones, écouteurs ou montres. Pour tester un appareil :")
        print("    python ble_ftms.py --probe")
        return

    if args.oublier:
        CUMUL["serie"] = None
        CUMUL["adresse"] = None
        sauver_cumul(force=True)
        print("Numéro de série oublié : le prochain appareil connecté sera mémorisé.")
        return

    if args.total is not None:
        # accepte la virgule française
        texte = args.total.replace(",", ".").strip()
        try:
            km = float(texte)
        except ValueError:
            print(f"Valeur invalide : {args.total} (attendu un nombre, ex: 16,6)")
            return
        CUMUL["total_m"] = int(round(km * 1000))
        sauver_cumul(force=True)
        print(f"Cumul fixé à {km:.2f} km ({CUMUL['total_m']} m).")
        print(f"Fichier : {FICHIER_ETAT}")
        return

    if args.serie:
        CUMUL["serie"] = args.serie
        sauver_cumul(force=True)

    if args.auto:
        async def gerer_auto(ws):
            alloue(ws)
            try:
                await ws.wait_closed()
            finally:
                libere(ws)

        async def servir_auto():
            demarrer_controle()
            async with websockets.serve(gerer_auto, "127.0.0.1", WS_PORT):
                print(f"WebSocket prêt sur ws://127.0.0.1:{WS_PORT}", flush=True)
                print(f"Cumul de distance conservé : {CUMUL['total_m']} m", flush=True)
                await asyncio.gather(diffuser(), auto_connect(args.control))

        await servir_auto()
        return

    if args.sniff:
        await espionner(args.sniff)
        return

    if args.target:
        async def servir():
            async with websockets.serve(gerer, "127.0.0.1", WS_PORT):
                print(f"WebSocket prêt sur ws://127.0.0.1:{WS_PORT}", flush=True)
                await asyncio.gather(diffuser(), cibler(args.target, controle=args.control))

        async def gerer(ws):
            alloue(ws)
            try:
                await ws.wait_closed()
            finally:
                libere(ws)

        await servir()
        return

    if args.diff:
        await scan_diff()
        return

    if args.probe:
        await sonde_appareils()
        return

    async def gerer(ws):
        alloue(ws)
        try:
            await ws.wait_closed()
        finally:
            libere(ws)

    async with websockets.serve(gerer, "127.0.0.1", WS_PORT):
        print(f"WebSocket prêt sur ws://127.0.0.1:{WS_PORT}", flush=True)
        await asyncio.gather(diffuser(), boucle_tapis(args.name, args.control, args.address))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
