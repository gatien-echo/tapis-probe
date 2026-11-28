# Kit tapis de course → OBS

Lit un tapis équipé du profil Bluetooth **FTMS** et publie les données en
WebSocket local pour OBS.

## Installation (Windows)

1. **Python** : installe-le depuis https://www.python.org/downloads/ en cochant
   **Add python.exe to PATH**.

   > **N'utilise pas la version du Microsoft Store.** Elle est verrouillee et
   > refuse de creer un environnement virtuel (erreur 0x80070005). Si elle est
   > deja installee, desinstalle-la avant d'installer celle de python.org.
2. Décompresse ce dossier où tu veux, par exemple `C:\tapis`.
3. Double-clique **installation.bat**. Il crée un environnement et installe
   `bleak` et `websockets`. À faire une seule fois.

## Utilisation

1. Branche le dongle Bluetooth, allume le tapis, **démarre la ceinture**
   quelques secondes (certaines consoles n'émettent qu'en séance).
2. Double-clique **demarrer.bat**.
   - Il liste d'abord les appareils à portée : cherche une ligne avec
     `00001826-0000-1000-8000-00805f9b34fb` dans les services.
   - Puis il se connecte, demande le contrôle FTMS et publie les données.
3. Le flux est disponible sur `ws://127.0.0.1:8899`.

Dans OBS : source **Navigateur** → fichier local.

- `overlay-plein-ecran.html` → 1920 × 1080, pour la télé
- `overlay-bandeau.html` → 1920 × 250, bandeau à poser au-dessus des caméras

Le plein écran affiche le **cumul** en grand ; le bandeau affiche cumul, vitesse,
allure et temps. Les deux font tourner
les logos sponsors du dossier `logos/` (un à la fois, fondu de 0,7 s, changement
toutes les 8 s, en continu). Sur le plein écran, Téléthon et Barbython restent
fixes à gauche du bandeau de logos ; les autres tournent.

Pour changer la cadence : constante `ROTATION_MS` en haut du script de chaque
overlay (8000 = 8 secondes).

Les deux lisent `ws://127.0.0.1:8899`. Style : fond #090909, accent rose #ff0a68.

## Format propriétaire Matrix

Les consoles Matrix exposent bien le service FTMS (`0x1826`), mais elles
transportent **leur propre trame de 32 octets** dans la caractéristique
`0x2ACD`, au lieu de la trame normalisée. Le script détecte ce format
automatiquement (en-tête `9e 1f`) et le décode.

Champs identifiés sur une capture réelle (paliers à 5 et 10 km/h) :

| Octets | Sens | Unité |
| --- | --- | --- |
| 2-3 | vitesse | centièmes de km/h (little-endian) |
| 6-7 | distance | mètres (little-endian) |
| 24 | secondes écoulées | s (repasse à 0 toutes les 256 s) |
| 26-27 | temps restant | s (compte à rebours) |

Le reste de la trame n'est pas encore interprété. Les trames FTMS standard
restent gérées pour les autres marques.

## Ce que le script envoie

```json
{
  "speed_kmh": 12.4,
  "distance_m": 4820,
  "incline_pct": 3.5,
  "calories": 312,
  "elapsed_s": 1394,
  "heart_rate": 148,
  "pace_min_km": 4.84
}
```

Les champs absents de la trame FTMS ne sont pas émis.

## Reconnexion automatique et cumul de distance

Certaines salles coupent l'alimentation du tapis toutes les deux heures : la
console redémarre, son adresse Bluetooth change, et sa distance repart de zéro.

```
venv\Scripts\python ble_ftms.py --auto
```

En mode `--auto`, le script scanne en boucle, identifie le tapis par son
**numéro de série** (lu à la première connexion réussie et mémorisé), et se
reconnecte seul après chaque coupure. Pour éviter toute ambiguïté au premier
lancement, indiquez le numéro de série lu par `--target` :

```
venv\Scripts\python ble_ftms.py --auto --serie CTM757E2005K00010
```

La **distance cumulée** est conservée dans `etat-tapis.json`, à côté du script.
Trois cas, et un seul règle à retenir : on n'additionne jamais deux fois la même
distance.

| Situation | Ce qui est ajouté |
| --- | --- |
| Première connexion, la console affiche déjà 1,1 km | ces 1,1 km |
| Coupure Bluetooth, la console continue de compter | seulement l'écart depuis la dernière trame |
| Redémarrage de la console (toutes les 2 h) | toute la distance affichée, qui est neuve |

Exemple : 114 km au fichier, la console redémarre et affiche 1,1 km à la
reconnexion → le cumul passe à 115,10 km. Un saut négatif de moins de 20 m est
considéré comme du bruit et ignoré. Le fichier survit au redémarrage du
PC. L'overlay affiche le cumul en grand et la distance de la séance en dessous.

Pour repartir d'un cumul connu (reprise en cours de saison, remise à zéro) :

```
venv\Scripts\python ble_ftms.py --total 16,6
```

La valeur est en kilomètres, la virgule française est acceptée, et le script
quitte après avoir écrit le fichier. Le cumul peut aussi être corrigé à la main
dans `etat-tapis.json` (champ `total_m`, en mètres) — script arrêté, et sans
toucher à `derniere_m`.

## Ligne de commande

```
venv\Scripts\python ble_ftms.py --list       # appareils à portée (rssi, adresse fixe ou non)
venv\Scripts\python ble_ftms.py --probe      # se connecte à chacun pour trouver le tapis
venv\Scripts\python ble_ftms.py --diff       # deux scans : isole les adresses stables
venv\Scripts\python ble_ftms.py --sniff 55:47:89:FB:85:29   # affiche toutes les trames reçues
venv\Scripts\python ble_ftms.py --address AA:BB:CC:DD:EE:FF --control   # cible directe
venv\Scripts\python ble_ftms.py             # connexion et lecture
venv\Scripts\python ble_ftms.py --control   # demande le contrôle FTMS d'abord
venv\Scripts\python ble_ftms.py --name Matrix   # filtre sur le nom
```

## Sécurité

`--control` envoie **uniquement** une demande de contrôle (`0x00`). Le script
n'envoie jamais d'ordre de démarrage, d'arrêt ou de vitesse. Avec le contrôle
FTMS activé sur la console, n'importe quelle application à portée peut en
revanche commander la ceinture : désactive l'option quand vous avez terminé.

## Si le tapis n'apparaît pas

- Vérifie que le dongle est bien reconnu (Gestionnaire de périphériques).
- Éteins et rallume le tapis, relance `--list`.
- Certaines consoles n'exposent FTMS que pendant une séance : lance la ceinture
  avant de scanner.
- Si le tapis n'expose pas FTMS du tout, il faudra passer par la carte de
  puissance (port CSAFE ou écoute du lien série).
