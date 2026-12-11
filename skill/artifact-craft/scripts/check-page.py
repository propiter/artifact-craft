#!/usr/bin/env python3
"""Revisa una pagina publicada como la ve la gente: a 390, 768 y 1366 px de ancho.

Mide lo que la barra de calidad de la skill pide y que a ojo se escapa: que no se salga hacia
los lados, que no haya texto de menos de 11 px, que el JavaScript no reviente, que las imagenes
carguen, y que tenga viewport y titulo. Lo corre `artifact publish` despues de publicar, para
todo el que publique (una persona, un agente, Nova): la calidad no depende de quien la hizo.

Uso:  check-page.py <url publicada>

Imprime el informe. Sale 0 si esta bien, 2 si hay algo que corregir y 3 si en esta maquina no
hay navegador (el informe dice que no se reviso). Sin CDP ni librerias: el navegador corre con
--dump-dom y el script medidor deja su resultado en el propio DOM. Va aislado (headless.py).
"""
import json
import re
import sys
import urllib.parse
import urllib.request

import headless

WIDTHS = (390, 768, 1366)
MIN_TEXT_PX = 11
MARK = "artifact-check-result"

# Corre antes que cualquier script de la pagina: asi ve sus errores desde el principio.
PROBE = r"""<script>(function () {
  var errors = [];
  addEventListener("error", function (e) { if (e.message) errors.push(e.message); }, true);
  function name(el) {
    var n = el.tagName.toLowerCase();
    if (el.id) n += "#" + el.id;
    else if (typeof el.className === "string" && el.className.trim()) n += "." + el.className.trim().split(/\s+/)[0];
    return n;
  }
  function visible(el) {
    var r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  }
  function measure() {
    var w = innerWidth, wide = [], small = [], broken = [];
    document.querySelectorAll("body *").forEach(function (el) {
      if (el.closest("[id^=nova], [class^=nova], #MARK")) return;
      var r = el.getBoundingClientRect();
      if (r.right > w + 1 && visible(el)) {
        var p = el.parentElement;
        if (!p || p.getBoundingClientRect().right <= w + 1) wide.push(name(el));
      }
      var own = Array.prototype.some.call(el.childNodes, function (c) { return c.nodeType === 3 && c.textContent.trim(); });
      if (own && visible(el) && parseFloat(getComputedStyle(el).fontSize) < MIN) small.push(name(el));
      if (el.tagName === "IMG" && el.complete && !el.naturalWidth) broken.push(el.getAttribute("src") || "");
    });
    var out = document.getElementById("MARK") || document.createElement("script");
    out.type = "application/json"; out.id = "MARK";
    out.textContent = JSON.stringify({
      overflow: document.documentElement.scrollWidth - w, wide: wide, small: small, broken: broken,
      errors: errors, viewport: !!document.querySelector("meta[name=viewport]"),
      title: (document.title || "").trim()
    });
    (document.body || document.documentElement).appendChild(out);
  }
  addEventListener("load", function () { setTimeout(measure, 800); });
  setTimeout(measure, 5000);
})();</script>
""".replace("MARK", MARK).replace("MIN", str(MIN_TEXT_PX))

DOCTYPE = re.compile(rb"^\s*(?:<!--.*?-->\s*)*<!doctype[^>]*>", re.I | re.S)
RESULT = re.compile(r'<script type="application/json" id="%s">(.*?)</script>' % MARK, re.S)


def instrument(html):
    m = DOCTYPE.match(html)
    cut = m.end() if m else 0
    return html[:cut] + PROBE.encode() + html[cut:]


def measure(browser, html, host, width):
    with headless.Page(instrument(html)) as page:
        dom = headless.run(browser, page, ["--window-size=%d,900" % width, "--virtual-time-budget=7000",
                                           "--dump-dom"], hosts=(host,))
    found = RESULT.findall((dom or b"").decode("utf-8", "replace"))
    return json.loads(found[-1]) if found else None


def short(names, n=3):
    seen = []
    for x in names:
        if x not in seen:
            seen.append(x)
    return ", ".join(seen[:n]) + (" y %d mas" % (len(seen) - n) if len(seen) > n else "")


def report(results):
    problems = []
    first = results[WIDTHS[0]]
    if not first["viewport"]:
        problems.append('falta <meta name="viewport" content="width=device-width, initial-scale=1">: '
                        "en el celular se ve diminuta")
    if not first["title"]:
        problems.append("falta <title>: el link sale sin nombre al pegarlo")
    for w in WIDTHS:
        r = results[w]
        if r["overflow"] > 1:
            problems.append("a %d px se sale %d px hacia los lados (%s)" % (w, r["overflow"], short(r["wide"]) or "?"))
    small = sorted({x for w in WIDTHS for x in results[w]["small"]})
    if small:
        problems.append("texto de menos de %d px (%s)" % (MIN_TEXT_PX, short(small)))
    errors = sorted({x for w in WIDTHS for x in results[w]["errors"]})
    for e in errors[:3]:
        problems.append("error de JavaScript: %s" % e[:200])
    broken = sorted({x for w in WIDTHS for x in results[w]["broken"]})
    if broken:
        problems.append("imagenes que no cargan (%s)" % short(broken))
    return problems


def main():
    if len(sys.argv) != 2:
        sys.exit("uso: check-page.py <url publicada>")
    url = sys.argv[1]
    host = urllib.parse.urlsplit(url).hostname or ""
    browser = headless.find_browser()
    if not browser:
        print("revision: no se hizo (no hay navegador headless en esta maquina)")
        return 3
    with urllib.request.urlopen(url, timeout=30) as resp:
        html = resp.read()
    results = {}
    for w in WIDTHS:
        r = measure(browser, html, host, w)
        if r is None:
            print("revision: no se pudo medir a %d px" % w)
            return 3
        results[w] = r
    problems = report(results)
    if not problems:
        print("revision: bien a %s px" % ", ".join(map(str, WIDTHS)))
        return 0
    print("revision: %d cosas por corregir (corrige y vuelve a publicar con el MISMO slug)" % len(problems))
    for p in problems:
        print("  - " + p)
    return 2


if __name__ == "__main__":
    sys.exit(main())
