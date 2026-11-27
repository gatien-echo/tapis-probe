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

import json
import os
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8000"))
MAX_RAPPORTS = 20
RAPPORTS = []
VERROU = threading.Lock()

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

(async () => {
  log("Scan du localhost de la console…");
  for (const port of PORTS) {
    if (await tenter(port)) {
      log(`  port ${port} ouvert`, "ok");
      resultats.ports.push(port);
    }
  }
  if (!resultats.ports.length) log("  aucun port ouvert sur cette liste", "non");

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
        if self.path in ("/", "/index.html"):
            self._envoyer(200, PAGE, "text/html; charset=utf-8")
        elif self.path.startswith("/dernier"):
            with VERROU:
                dernier = RAPPORTS[-1] if RAPPORTS else {"erreur": "aucun rapport reçu"}
            self._envoyer(200, json.dumps(dernier, ensure_ascii=False, indent=2))
        elif self.path.startswith("/rapports"):
            with VERROU:
                liste = [{"recu_le": r.get("recu_le"), "ports": r.get("ports"),
                          "agent": r.get("userAgent")} for r in RAPPORTS]
            self._envoyer(200, json.dumps(liste, ensure_ascii=False, indent=2))
        elif self.path.startswith("/sante"):
            self._envoyer(200, json.dumps({"ok": True, "rapports": len(RAPPORTS)}))
        else:
            self._envoyer(404, json.dumps({"erreur": "chemin inconnu"}))

    def do_POST(self):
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
