#!/usr/bin/env python3
"""Genera la vista previa (1200x630) de un artifact.

Es la imagen que despues va como `og:image`: sin ella, pegar el link en un chat no muestra
nada. Usa un navegador headless en modo captura — NO habla CDP ni necesita ninguna libreria,
porque el cliente del hub es bash + python3 y nada mas.

Uso:  make-preview.py <archivo.html> <salida.png> [ancho] [alto]

Sale 0 si la genero y 3 si en esta maquina no hay navegador. El 3 NO es un error: el artifact
se publica igual, sin vista previa. Degradar bien es parte del contrato.

La captura se publica, y el HTML puede venir de un agente que leyo texto ajeno: la pagina no
debe poder mostrar nada de esta maquina. Por eso se sirve sola desde un servidor efimero en
127.0.0.1 (desde http el navegador no abre file://) y toda la red sale por un proxy que no existe,
salvo las CDN publicas de fuentes y librerias (CDN_PUBLICAS).
"""
import os
import shutil
import glob
import http.server
import socketserver
import subprocess
import threading
import sys
import tempfile

# En orden de preferencia. Chrome/Chromium comparten los flags de captura; Edge y Brave son
# el mismo motor y suelen estar donde uno no mira.
CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "chrome", "microsoft-edge", "microsoft-edge-stable", "brave-browser", "brave")
MAC_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
             "/Applications/Chromium.app/Contents/MacOS/Chromium",
             "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")


def find_browser():
    for name in CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    for path in MAC_PATHS:
        if os.path.exists(path):
            return path
    return playwright_chromium()


def playwright_chromium():
    """El Chromium que baja `playwright install`: suele estar en servidores sin navegador del sistema."""
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""), os.path.expanduser("~/.cache/ms-playwright")]
    found = []
    for root in filter(None, roots):
        for exe in glob.glob(os.path.join(root, "chromium-*", "chrome-linux*", "chrome")):
            try:
                found.append((int(exe.split("chromium-")[-1].split(os.sep)[0]), exe))
            except ValueError:
                continue
    found = [(v, exe) for v, exe in found if os.access(exe, os.X_OK)]
    return max(found)[1] if found else None


CDN_PUBLICAS = ("fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net", "cdnjs.cloudflare.com",
                "unpkg.com", "esm.sh", "cdn.tailwindcss.com", "rsms.me", "api.fontshare.com", "cdn.fontshare.com")


def serve_page(html):
    """Sirve SOLO esta pagina en 127.0.0.1 y devuelve (servidor, puerto)."""
    class Pagina(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ok = self.path.split("?")[0] in ("/", "/index.html")
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if ok:
                self.wfile.write(html)

        def log_message(self, *args):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def main():
    if len(sys.argv) < 3:
        sys.exit("uso: make-preview.py <archivo.html> <salida.png> [ancho] [alto]")
    src, out = sys.argv[1], sys.argv[2]
    w = sys.argv[3] if len(sys.argv) > 3 else "1200"
    h = sys.argv[4] if len(sys.argv) > 4 else "630"
    if not os.path.isfile(src):
        sys.exit("no existe %s" % src)

    browser = find_browser()
    if not browser:
        print("no hay navegador headless en esta maquina: se publica igual, sin vista previa",
              file=sys.stderr)
        return 3

    out = os.path.abspath(out)
    with open(src, "rb") as fh:
        srv, port = serve_page(fh.read())
    # "<-loopback>" quita el atajo que deja pasar 127.0.0.1 sin proxy: solo esta pagina sale directo.
    bypass = ";".join(("<-loopback>", "127.0.0.1:%d" % port) + CDN_PUBLICAS)
    profile = tempfile.mkdtemp(prefix="wl-preview-")
    base = [browser, "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
            "--force-device-scale-factor=1", "--window-size=%s,%s" % (w, h),
            "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=" + bypass,
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--user-data-dir=" + profile, "--screenshot=" + out, "http://127.0.0.1:%d/" % port]
    try:
        for mode in ("--headless=new", "--headless"):     # el viejo no entiende el nuevo
            if os.path.exists(out):
                os.remove(out)
            try:
                subprocess.run([base[0], mode] + base[1:],
                               capture_output=True, timeout=90)
            except subprocess.TimeoutExpired:
                continue
            if os.path.exists(out) and os.path.getsize(out) > 1000:
                return 0
        print("no pude generar la vista previa", file=sys.stderr)
        return 1
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())