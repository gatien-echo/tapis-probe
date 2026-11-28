#!/usr/bin/env python3
"""Sonde locale de tapis — version hébergée.

Sert une page qui, chargée DANS le navigateur de la console du tapis, scanne son
localhost et renvoie les résultats ici. Permet de découvrir un éventuel service
local (HTTP ou WebSocket) qui expose vitesse et distance.

  GET  /            la page sonde
  POST /rapport     reçoit le rapport (JSON) envoyé par la page
  GET  /dernier     le dernier rapport reçu, en JSON
  GET  /rapports    la liste des rapports récents

Python standard uniquement, aucune dépendance.
"""

import io
import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import zipfile

DOSSIER_FICHIERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'files')

PORT = int(os.environ.get("PORT", "8000"))
MAX_RAPPORTS = 20
RAPPORTS = []
VERROU = threading.Lock()
DERNIER_ECHANTILLON = {}

PAGE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sonde tapis</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:system-ui,sans-serif;background:#0d1b26;color:#e8f0f6;padding:24px;line-height:1.5}
  h1{font-size:20px;margin-bottom:6px}
  .sous{font-size:14px;color:#8fa6b8;margin-bottom:20px}
  #journal{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;white-space:pre-wrap}
  .ok{color:#4ade80}.non{color:#64748b}.trouve{color:#fbbf24;font-weight:600}
  .titre{color:#38bdf8;margin-top:14px;font-weight:600}
  .fin{margin-top:18px;padding:12px 16px;border-radius:8px;background:#12304a;font-size:14px}
</style>
</head>
<body>
<h1>Sonde locale du tapis</h1>
<p class="sous">Cette page scanne le localhost de la console. Laisse-la ouverte une minute.</p>
<div id="journal"></div>
<div id="fin"></div>

<script>
const PORTS = [80, 81, 443, 3000, 3001, 4000, 5000, 5001, 5555, 6000, 7000,
               8000, 8001, 8008, 8010, 8080, 8081, 8088, 8443, 8888, 9000,
               9090, 9091, 10000, 12345];
const CHEMINS = ["/", "/api", "/api/status", "/api/data", "/status", "/state",
                 "/data", "/info", "/metrics", "/workout", "/treadmill", "/v1/status"];
const journal = document.getElementById("journal");

// Un WebView Android peut exposer un pont natif (addJavascriptInterface) :
// l'interface HTML parle alors au Java sans passer par le réseau.
function chercherPont() {
  const connus = new Set(["window","self","document","name","location","customElements","history",
    "locationbar","menubar","personalbar","scrollbars","statusbar","toolbar","status","closed",
    "frames","length","top","opener","parent","frameElement","navigator","origin","external",
    "screen","innerWidth","innerHeight","scrollX","pageXOffset","scrollY","pageYOffset",
    "visualViewport","screenX","screenY","outerWidth","outerHeight","devicePixelRatio",
    "clientInformation","screenLeft","screenTop","defaultStatus","defaultstatus","styleMedia",
    "onbeforexrselect","onabort","onbeforeinput","onblur","oncancel","oncanplay","oncanplaythrough",
    "onchange","onclick","onclose","oncontextlost","oncontextmenu","oncontextrestored","oncuechange",
    "ondblclick","ondrag","ondragend","ondragenter","ondragleave","ondragover","ondragstart","ondrop",
    "ondurationchange","onemptied","onended","onerror","onfocus","onformdata","oninput","oninvalid",
    "onkeydown","onkeypress","onkeyup","onload","onloadeddata","onloadedmetadata","onloadstart",
    "onmousedown","onmouseenter","onmouseleave","onmousemove","onmouseout","onmouseover","onmouseup",
    "onmousewheel","onpause","onplay","onplaying","onprogress","onratechange","onreset","onresize",
    "onscroll","onsecuritypolicyviolation","onseeked","onseeking","onselect","onslotchange","onstalled",
    "onsubmit","onsuspend","ontimeupdate","ontoggle","onvolumechange","onwaiting","onwebkitanimationend",
    "onwebkitanimationiteration","onwebkitanimationstart","onwebkittransitionend","onwheel","onauxclick",
    "ongotpointercapture","onlostpointercapture","onpointerdown","onpointermove","onpointerrawupdate",
    "onpointerup","onpointercancel","onselectstart","onselectionchange","onanimationend","onanimationiteration",
    "onanimationstart","ontransitionrun","ontransitionstart","ontransitionend","ontransitioncancel",
    "onafterprint","onbeforeprint","onbeforeunload","onhashchange","onlanguagechange","onmessage",
    "onmessageerror","onoffline","ononline","onpagehide","onpagereveal","onpageshow","onpageswap",
    "onpopstate","onrejectionhandled","onstorage","onunhandledrejection","onunload","crossOriginIsolated",
    "scheduler","cookieStore","performance","atob","btoa","fetch","setTimeout","clearTimeout","setInterval",
    "clearInterval","queueMicrotask","structuredClone","requestAnimationFrame","cancelAnimationFrame",
    "requestIdleCallback","cancelIdleCallback","getComputedStyle","matchMedia","moveBy","moveTo","resizeBy",
    "resizeTo","scroll","scrollBy","scrollTo","getSelection","find","webkitRequestAnimationFrame",
    "webkitCancelAnimationFrame","webkitCancelRequestAnimationFrame","chrome","caches","cookieStore",
    "ondevicemotion","ondeviceorientation","ondeviceorientationabsolute","launchQueue","sharedStorage",
    "documentPictureInPicture","webkitstorageinfo","localStorage","sessionStorage","indexedDB","crypto",
    "CSS","customElements","trustedTypes","app","Native","Android","JHT","jht","matrix","Matrix",
    "treadmill","control","bridge","jsInterface","JSInterface","console","frames","Math","JSON"]);
  const bruit = new Set(["globalThis","Intl","Atomics","Reflect","Temporal","WebAssembly",
    "BigInt","WeakRef","FinalizationRegistry","SharedArrayBuffer","Temporal",
    "TextEncoder","TextDecoder","URL","URLSearchParams","Blob","File","FormData",
    "Headers","Request","Response","AbortController","AbortSignal","EventSource",
    "MessageChannel","MessagePort","ReadableStream","WritableStream","TransformStream",
    "CompressionStream","DecompressionStream","BroadcastChannel","Notification",
    "PaymentRequest","Image","Audio","Path2D","OffscreenCanvas","DOMRect","DOMPoint",
    "DOMMatrix","CSSStyleSheet","Screen","VisualViewport","Storage","IDBFactory"]);
  const suspects = [];
  for (const cle of Object.getOwnPropertyNames(window)) {
    if (connus.has(cle) || bruit.has(cle)) continue;
    try {
      const v = window[cle];
      const t = typeof v;
      // les constructeurs (nom en majuscule) sont du bruit : un pont natif est un objet
      if (t === "function" && /^[A-Z]/.test(cle)) continue;
      if (t === "object" || t === "function") {
        const methodes = [];
        if (v && typeof v === "object") {
          for (const m of Object.getOwnPropertyNames(v)) {
            if (typeof v[m] === "function") methodes.push(m);
          }
        }
        suspects.push({ nom: cle, type: t, methodes: methodes.slice(0, 25) });
      }
    } catch (e) {}
  }
  // noms fréquents de ponts natifs, même si énumérés ailleurs
  for (const nom of ["Android","Native","app","JHT","jht","Matrix","matrix","treadmill",
                     "control","Control","bridge","Bridge","jsBridge","JSBridge"]) {
    if (window[nom] && !suspects.some(s => s.nom === nom)) {
      const methodes = [];
      try { for (const m of Object.getOwnPropertyNames(window[nom])) if (typeof window[nom][m] === "function") methodes.push(m); } catch (e) {}
      suspects.push({ nom, type: typeof window[nom], methodes: methodes.slice(0, 25) });
    }
  }
  return suspects;
}
const resultats = { ports: [], services: [], userAgent: navigator.userAgent, date: new Date().toISOString() };

function log(txt, classe) {
  const d = document.createElement("div");
  if (classe) d.className = classe;
  d.textContent = txt;
  journal.appendChild(d);
}

function motsCles(corps) {
  const liste = ["speed", "distance", "pace", "incline", "calorie", "elapsed",
                 "treadmill", "workout", "belt", "rpm", "session"];
  const bas = (corps || "").toLowerCase();
  return liste.filter(m => new RegExp("(^|[^a-z])" + m + "([^a-z]|$)").test(bas));
}

async function tenter(port) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 700);
  try {
    await fetch(`http://127.0.0.1:${port}/`, { mode: "no-cors", cache: "no-store", signal: ctrl.signal });
    return true;
  } catch (e) { return false; } finally { clearTimeout(t); }
}

async function lire(port, chemin) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 900);
  try {
    const r = await fetch(`http://127.0.0.1:${port}${chemin}`, { cache: "no-store", signal: ctrl.signal });
    const texte = await r.text();
    return { port, chemin, statut: r.status, type: r.headers.get("content-type"), corps: texte.slice(0, 400) };
  } catch (e) { return null; } finally { clearTimeout(t); }
}

function testerWS(port) {
  return new Promise((resolve) => {
    let fini = false;
    const fin = (ok) => { if (!fini) { fini = true; resolve(ok); } };
    setTimeout(() => fin(false), 1200);
    try {
      const ws = new WebSocket(`ws://127.0.0.1:${port}/`);
      ws.onopen = () => { fin(true); ws.close(); };
      ws.onerror = () => fin(false);
    } catch (e) { fin(false); }
  });
}

async function scanComplet(debut, fin) {
  // balayage par lots : Chrome limite les connexions simultanées par hôte
  const LOT = 150;
  let trouves = [];
  for (let base = debut; base <= fin; base += LOT) {
    const lot = [];
    for (let p = base; p < Math.min(base + LOT, fin + 1); p++) lot.push(p);
    const res = await Promise.all(lot.map(async (p) => ((await tenter(p)) ? p : null)));
    trouves = trouves.concat(res.filter(Boolean));
    if ((base - debut) % 3000 === 0) log(`  … ${base} ports testés`, "non");
  }
  return trouves;
}

(async () => {
  const params = new URLSearchParams(location.search);
  const complet = params.get("full") === "1";
  const borneMin = parseInt(params.get("from") || "1", 10);
  const borneMax = parseInt(params.get("to") || "65535", 10);

  if (complet) {
    log(`Scan COMPLET des ports ${borneMin} à ${borneMax}… (quelques minutes)`);
    resultats.ports = await scanComplet(borneMin, borneMax);
    log(resultats.ports.length ? `  ports trouvés : ${resultats.ports.join(", ")}` : "  aucun port ouvert sur toute la plage", resultats.ports.length ? "trouve" : "non");
  } else {
    log("Scan du localhost de la console…");
    for (const port of PORTS) {
      if (await tenter(port)) {
        log(`  port ${port} ouvert`, "ok");
        resultats.ports.push(port);
      }
    }
    if (!resultats.ports.length) log("  aucun port ouvert sur cette liste", "non");
  }

  for (const port of resultats.ports) {
    if (await testerWS(port)) {
      log(`  port ${port} : WebSocket disponible`, "trouve");
      resultats.services.push({ port, chemin: "(ws)", statut: "101", corps: "websocket", mots: ["websocket"] });
    }
    log(`Interrogation du port ${port}…`, "titre");
    let lisible = false;
    for (const chemin of CHEMINS) {
      const r = await lire(port, chemin);
      if (!r) continue;
      lisible = true;
      const mots = motsCles(r.corps);
      resultats.services.push({ ...r, mots });
      if (mots.length) {
        log(`  ${chemin} → ${r.statut} ⚑ ${mots.join(", ")}`, "trouve");
        log("    " + r.corps.replace(/\s+/g, " ").slice(0, 200));
      } else if (r.statut === 200) {
        log(`  ${chemin} → 200 (${r.type || "sans type"})`, "ok");
      }
    }
    if (!lisible) {
      log(`  port ${port} : ouvert mais illisible (CORS)`, "non");
      resultats.services.push({ port, chemin: "(cors)", statut: "bloqué", corps: "", mots: [] });
    }
  }

  const ponts = chercherPont();
  resultats.ponts = ponts;
  if (ponts.length) {
    log("Ponts JavaScript détectés :", "trouve");
    for (const p of ponts) log(`  window.${p.nom} (${p.type})${p.methodes.length ? " : " + p.methodes.join(", ") : ""}`, "trouve");
  } else {
    log("Aucun pont JavaScript exposé à cette page", "non");
  }

  log("Envoi du rapport…", "titre");
  try {
    const rep = await fetch("/rapport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(resultats),
    });
    document.getElementById("fin").textContent = rep.ok
      ? "Rapport transmis. Tu peux fermer cette page."
      : "Échec de l'envoi du rapport.";
  } catch (e) {
    document.getElementById("fin").textContent = "Échec de l'envoi : " + e;
  }
})();
</script>
</body>
</html>
"""


PAGE_BLE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tapis — Bluetooth</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:system-ui,sans-serif;background:#0d1b26;color:#e8f0f6;padding:24px;line-height:1.5}
  h1{font-size:20px;margin-bottom:4px}
  .sous{font-size:13px;color:#8fa6b8;margin-bottom:20px}
  #etat{margin:16px 0;font-size:14px}
  button{font:inherit;font-weight:600;padding:12px 20px;border:0;border-radius:8px;
         background:#006fa0;color:#fff;cursor:pointer}
  button:disabled{background:#3a4a58;cursor:default}
  table{border-collapse:collapse;margin-top:18px;width:100%;max-width:520px}
  td{border-bottom:1px solid #1e3345;padding:8px 4px;font-size:15px}
  td:last-child{text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
  .ok{color:#4ade80}.non{color:#f87171}
  #journal{font-family:ui-monospace,monospace;font-size:12px;color:#8fa6b8;margin-top:18px;white-space:pre-wrap}
</style>
</head>
<body>
<h1>Lecture du tapis en Bluetooth</h1>
<p class="sous">Web Bluetooth · profil FTMS · ce téléphone ou cette console devient la passerelle</p>

<div id="etat">Vérification des capacités…</div>
<button id="bouton" disabled>Connecter le tapis</button>

<table>
  <tr><td>Vitesse</td><td id="v">—</td></tr>
  <tr><td>Distance</td><td id="d">—</td></tr>
  <tr><td>Temps</td><td id="t">—</td></tr>
  <tr><td>Inclinaison</td><td id="i">—</td></tr>
  <tr><td>Calories</td><td id="c">—</td></tr>
  <tr><td>Cardio</td><td id="h">—</td></tr>
</table>

<div id="journal"></div>

<script>
const FTMS = 0x1826, TREADMILL_DATA = 0x2acd;
const $ = (id) => document.getElementById(id);
const journal = (t) => { $("journal").textContent += t + "\n"; };
let dernier = {};

function capacite() {
  if (!navigator.bluetooth) {
    $("etat").innerHTML = '<span class="non">Web Bluetooth indisponible</span> — ce navigateur est une WebView ' +
      'ou la fonctionnalité est désactivée. Utilise un téléphone Android avec Chrome.';
    return;
  }
  $("etat").innerHTML = '<span class="ok">Web Bluetooth disponible</span> — on peut tenter la connexion.';
  $("bouton").disabled = false;
}

async function connecter() {
  $("bouton").disabled = true;
  try {
    journal("Recherche d'un tapis FTMS…");
    const device = await navigator.bluetooth.requestDevice({
      filters: [{ services: [FTMS] }],
      optionalServices: [FTMS],
    });
    journal("Trouvé : " + (device.name || device.id));
    const serveur = await device.gatt.connect();
    const service = await serveur.getPrimaryService(FTMS);
    const carac = await service.getCharacteristic(TREADMILL_DATA);
    journal("Notifications activées.");
    carac.addEventListener("characteristicvaluechanged", (e) => traiter(e.target.value));
    await carac.startNotifications();
    $("etat").innerHTML = '<span class="ok">Connecté — les valeurs se mettent à jour.</span>';
    journal("En attente des trames…");
  } catch (e) {
    journal("Échec : " + e.message);
    $("etat").innerHTML = '<span class="non">Connexion impossible</span>';
    $("bouton").disabled = false;
  }
}

// décodage de Treadmill Data (0x2ACD), même logique que le script Python
function traiter(dv) {
  const flags = dv.getUint16(0, true);
  let i = 2;
  const out = {};
  if (!(flags & 0x0001)) { out.speed_kmh = dv.getUint16(i, true) / 100; i += 2; }
  if (flags & 0x0002) { out.avg_speed_kmh = dv.getUint16(i, true) / 100; i += 2; }
  if (flags & 0x0004) { out.distance_m = dv.getUint8(i) | (dv.getUint8(i+1) << 8) | (dv.getUint8(i+2) << 16); i += 3; }
  if (flags & 0x0008) { out.incline_pct = dv.getInt16(i, true) / 10; out.ramp_angle_deg = dv.getInt16(i+2, true) / 10; i += 4; }
  if (flags & 0x0010) { i += 4; }
  if (flags & 0x0020) { i += 1; }
  if (flags & 0x0040) { i += 1; }
  if (flags & 0x0080) { out.calories = dv.getUint16(i, true); i += 2; }
  if (flags & 0x0100) { out.heart_rate = dv.getUint8(i); i += 1; }
  if (flags & 0x0200) { out.met = dv.getUint8(i) / 10; i += 1; }
  if (flags & 0x0400) { out.elapsed_s = dv.getUint16(i, true); i += 2; }
  afficher(out);
  envoyer(out);
}

const fr = (n, d = 1) => (n === undefined ? "—" : Number(n).toFixed(d).replace(".", ","));
function afficher(o) {
  if (o.speed_kmh !== undefined) $("v").textContent = fr(o.speed_kmh) + " km/h";
  if (o.distance_m !== undefined) $("d").textContent = fr(o.distance_m / 1000, 2) + " km";
  if (o.elapsed_s !== undefined) $("t").textContent = Math.floor(o.elapsed_s / 60) + ":" + String(o.elapsed_s % 60).padStart(2, "0");
  if (o.incline_pct !== undefined) $("i").textContent = fr(o.incline_pct) + " %";
  if (o.calories !== undefined) $("c").textContent = o.calories + " kcal";
  if (o.heart_rate !== undefined) $("h").textContent = o.heart_rate + " bpm";
}

// relais vers le serveur : c'est ce qui alimente OBS
async function envoyer(o) {
  Object.assign(dernier, o);
  try {
    await fetch("/echantillon", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dernier),
    });
  } catch (e) { /* on ne bloque pas sur une perte réseau */ }
}

$("bouton").addEventListener("click", connecter);
capacite();
</script>
</body>
</html>
"""


PAGE_FICHIERS = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kit tapis — telechargement</title>
<style>
 body{font-family:system-ui,sans-serif;background:#0d1b26;color:#e8f0f6;padding:28px;line-height:1.6;max-width:760px;margin:0 auto}
 h1{font-size:22px;margin-bottom:6px}
 p.sous{color:#8fa6b8;font-size:14px;margin-bottom:22px}
 a{display:block;padding:12px 16px;margin-bottom:8px;background:#12304a;border-radius:8px;
   color:#e8f0f6;text-decoration:none;font-weight:600}
 a:hover{background:#17405f}
 a span{display:block;font-weight:400;font-size:13px;color:#8fa6b8;margin-top:2px}
 .zip{background:#006fa0}
 .zip:hover{background:#0284c7}
 ol{margin:18px 0 0 20px;font-size:14px;color:#c6d6e2}
 li{margin-bottom:8px}
 code{background:#1b3345;padding:2px 6px;border-radius:4px;font-size:13px}
</style></head><body>
<h1>Kit tapis de course</h1>
<p class="sous">Script Python qui lit le tapis en Bluetooth (FTMS) et publie les donnees pour OBS.</p>

<a class="zip" href="/fichiers/tout.zip">Tout telecharger (.zip)<span>les quatre fichiers, pret a decompresser</span></a>

<a href="/fichiers/ble_ftms.py">ble_ftms.py<span>le lecteur Bluetooth, publie en WebSocket</span></a>
<a href="/fichiers/overlay.html">overlay.html<span>la barre a afficher dans OBS</span></a>
<a href="/fichiers/installation.bat">installation.bat<span>a double-cliquer une fois : cree l'environnement et installe bleak</span></a>
<a href="/fichiers/demarrer.bat">demarrer.bat<span>liste les appareils puis lance la lecture</span></a>
<a href="/fichiers/README.md">README.md<span>la documentation</span></a>
<p style="margin-top:14px;font-size:13px;color:#8fa6b8">Le zip contient aussi le dossier
<code>logos/</code> avec les sponsors : garde-le a cote des fichiers HTML, les overlays
y font reference.</p>

<h2 style="font-size:16px;margin-top:26px">Marche a suivre</h2>
<ol>
 <li>Decompresse le zip dans un dossier, par exemple <code>C:\tapis</code>.</li>
 <li>Double-clique <code>installation.bat</code> (une seule fois).</li>
 <li>Branche le dongle Bluetooth, allume le tapis, lance la ceinture.</li>
 <li>Double-clique <code>demarrer.bat</code> et regarde si le tapis apparait.</li>
 <li>Dans OBS : source Navigateur, fichier local <code>overlay.html</code>, 1920x1080.</li>
</ol>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "sonde-tapis/1.0"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _envoyer(self, code, corps, type_="application/json; charset=utf-8"):
        donnees = corps.encode("utf-8") if isinstance(corps, str) else corps
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(donnees)

    def do_GET(self):
        chemin = self.path.split("?")[0]
        if chemin in ("/", "/index.html"):
            self._envoyer(200, PAGE, "text/html; charset=utf-8")
        elif chemin.startswith("/dernier"):
            with VERROU:
                dernier = RAPPORTS[-1] if RAPPORTS else {"erreur": "aucun rapport reçu"}
            self._envoyer(200, json.dumps(dernier, ensure_ascii=False, indent=2))
        elif chemin.startswith("/rapports"):
            with VERROU:
                liste = [{"recu_le": r.get("recu_le"), "ports": r.get("ports"),
                          "agent": r.get("userAgent")} for r in RAPPORTS]
            self._envoyer(200, json.dumps(liste, ensure_ascii=False, indent=2))
        elif chemin == "/fichiers" or chemin == "/fichiers/":
            self._envoyer(200, PAGE_FICHIERS, "text/html; charset=utf-8")
        elif chemin.startswith("/fichiers/") and chemin.endswith(".zip"):
            memoire = io.BytesIO()
            with zipfile.ZipFile(memoire, "w", zipfile.ZIP_DEFLATED) as z:
                for racine, dossiers, fichiers in os.walk(DOSSIER_FICHIERS):
                    dossiers[:] = [d for d in dossiers if d != "__pycache__"]
                    for nom in sorted(fichiers):
                        if nom.endswith(".pyc"):
                            continue
                        chemin_fichier = os.path.join(racine, nom)
                        relatif = os.path.relpath(chemin_fichier, DOSSIER_FICHIERS)
                        z.write(chemin_fichier, relatif)
            donnees = memoire.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            nom_zip = os.path.basename(chemin) or "kit-tapis.zip"
            self.send_header("Content-Disposition", f'attachment; filename="{nom_zip}"')
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Content-Length", str(len(donnees)))
            self.end_headers()
            self.wfile.write(donnees)
        elif chemin.startswith("/fichiers/"):
            nom = os.path.basename(chemin)
            fichier = os.path.join(DOSSIER_FICHIERS, nom)
            if not os.path.isfile(fichier):
                self._envoyer(404, json.dumps({"erreur": "fichier inconnu"}))
                return
            with open(fichier, "rb") as f:
                donnees = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{nom}"')
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Content-Length", str(len(donnees)))
            self.end_headers()
            self.wfile.write(donnees)
        elif chemin.startswith("/ble"):
            self._envoyer(200, PAGE_BLE, "text/html; charset=utf-8")
        elif chemin.startswith("/direct"):
            with VERROU:
                self._envoyer(200, json.dumps(DERNIER_ECHANTILLON))
        elif chemin.startswith("/sante"):
            self._envoyer(200, json.dumps({"ok": True, "rapports": len(RAPPORTS)}))
        else:
            self._envoyer(404, json.dumps({"erreur": "chemin inconnu"}))

    def do_POST(self):
        chemin = self.path.split("?")[0]

        if chemin == "/echantillon":
            try:
                taille = int(self.headers.get("Content-Length", 0))
                mesure = json.loads(self.rfile.read(taille))
            except Exception:
                self._envoyer(400, json.dumps({"erreur": "mesure invalide"}))
                return
            mesure["recu_le"] = datetime.now().isoformat(timespec="seconds")
            with VERROU:
                DERNIER_ECHANTILLON.clear()
                DERNIER_ECHANTILLON.update(mesure)
            self._envoyer(200, json.dumps({"ok": True}))
            return

        if not self.path.startswith("/rapport"):
            self._envoyer(404, json.dumps({"erreur": "chemin inconnu"}))
            return
        try:
            taille = int(self.headers.get("Content-Length", 0))
        except ValueError:
            taille = 0
        if taille <= 0 or taille > 200_000:
            self._envoyer(400, json.dumps({"erreur": "taille invalide"}))
            return
        try:
            rapport = json.loads(self.rfile.read(taille))
        except Exception:
            self._envoyer(400, json.dumps({"erreur": "json invalide"}))
            return

        rapport["recu_le"] = datetime.now().isoformat(timespec="seconds")
        rapport["ip"] = self.headers.get("X-Forwarded-For", self.address_string())
        with VERROU:
            RAPPORTS.append(rapport)
            del RAPPORTS[:-MAX_RAPPORTS]
        self._afficher(rapport)
        self._envoyer(200, json.dumps({"ok": True}))

    def _afficher(self, r):
        print("\n" + "=" * 60, flush=True)
        print("RAPPORT DE CONSOLE", flush=True)
        print("agent :", r.get("userAgent"), flush=True)
        print("ports :", r.get("ports") or "aucun", flush=True)
        for s in r.get("services", []):
            if s.get("mots"):
                print(f"  ⚑ {s['port']}{s['chemin']} → {s['statut']} {s['mots']}", flush=True)
        print("=" * 60, flush=True)


def main():
    serveur = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Sonde prête sur le port {PORT}", flush=True)
    serveur.serve_forever()


if __name__ == "__main__":
    main()
