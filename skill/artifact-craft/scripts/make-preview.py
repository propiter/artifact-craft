#!/usr/bin/env python3
"""Genera la vista previa (1200x630) de un artifact.

Es la imagen que despues va como `og:image`: sin ella, pegar el link en un chat no muestra
nada. Usa un navegador headless en modo captura — NO habla CDP ni necesita ninguna libreria,
porque el cliente del hub es bash + python3 y nada mas.

Uso:  make-preview.py <archivo.html> <salida.png> [ancho] [alto]

Sale 0 si la genero y 3 si en esta maquina no hay navegador. El 3 NO es un error: el artifact
se publica igual, sin vista previa. Degradar bien es parte del contrato. La captura se publica:
el navegador va aislado (headless.py).
"""
import os
import sys

import headless


def main():
    if len(sys.argv) < 3:
        sys.exit("uso: make-preview.py <archivo.html> <salida.png> [ancho] [alto]")
    src, out = sys.argv[1], os.path.abspath(sys.argv[2])
    w = sys.argv[3] if len(sys.argv) > 3 else "1200"
    h = sys.argv[4] if len(sys.argv) > 4 else "630"
    if not os.path.isfile(src):
        sys.exit("no existe %s" % src)
    browser = headless.find_browser()
    if not browser:
        print("no hay navegador headless en esta maquina: se publica igual, sin vista previa",
              file=sys.stderr)
        return 3
    if os.path.exists(out):
        os.remove(out)
    with open(src, "rb") as fh, headless.Page(fh.read()) as page:
        headless.run(browser, page, ["--window-size=%s,%s" % (w, h), "--screenshot=" + out])
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return 0
    print("no pude generar la vista previa", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
