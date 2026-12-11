"""Navegador headless aislado, compartido por make-preview.py y check-page.py.

El HTML que se abre puede venir de un agente que leyo texto ajeno, y lo que sale (una captura,
una medicion) se publica: la pagina no debe poder mostrar ni tocar nada de esta maquina. Por eso
se sirve sola desde un servidor efimero en 127.0.0.1 (desde http el navegador no abre file://) y
toda la red sale por un proxy que no existe, salvo las CDN publicas de fuentes y librerias y los
hosts que pida quien llama (el hub, para el runtime de la pagina).
"""
import glob
import http.server
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading

# En orden de preferencia. Chrome/Chromium comparten los flags; Edge y Brave son el mismo motor
# y suelen estar donde uno no mira.
CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "chrome", "microsoft-edge", "microsoft-edge-stable", "brave-browser", "brave")
MAC_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
             "/Applications/Chromium.app/Contents/MacOS/Chromium",
             "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
CDN_PUBLICAS = ("fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net", "cdnjs.cloudflare.com",
                "unpkg.com", "esm.sh", "cdn.tailwindcss.com", "rsms.me", "api.fontshare.com", "cdn.fontshare.com")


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


class Page:
    """Sirve SOLO este HTML en 127.0.0.1 mientras dura el `with`."""

    def __init__(self, html):
        body = html

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                ok = self.path.split("?")[0] in ("/", "/index.html")
                self.send_response(200 if ok else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if ok:
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = "http://127.0.0.1:%d/" % self.port

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def run(browser, page, args, hosts=(), timeout=90):
    """Abre `page` con `args` (--screenshot, --dump-dom...) y la red cerrada. Devuelve el stdout del
    primer modo headless que termina, o None."""
    # "<-loopback>" quita el atajo que deja pasar 127.0.0.1 sin proxy: solo esta pagina sale directo.
    bypass = ";".join(("<-loopback>", "127.0.0.1:%d" % page.port) + CDN_PUBLICAS + tuple(hosts))
    profile = tempfile.mkdtemp(prefix="headless-")
    base = ["--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
            "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=" + bypass,
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--user-data-dir=" + profile] + list(args) + [page.url]
    try:
        for mode in ("--headless=new", "--headless"):     # el viejo no entiende el nuevo
            try:
                done = subprocess.run([browser, mode] + base, capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                continue
            if done.returncode == 0:
                return done.stdout
        return None
    finally:
        shutil.rmtree(profile, ignore_errors=True)
