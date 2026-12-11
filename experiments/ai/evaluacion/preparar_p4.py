#!/usr/bin/env python3
"""Prepara, SIN cambiar de rama, el material de evaluación de P4 (AI-006).

Lee con `git show`/`git ls-tree` la rama `origin/feature/productodemo` (por defecto) y escribe SOLO bajo `.local-ai/`
(ignorado por Git: las fotos no entran al repositorio):
  .local-ai/images/p4/<caso>/<grupo>/<archivo>.jpg      fotografías de demostración (licencia Pexels, ver manifiesto)
  .local-ai/evaluacion/p4/<id>.json                      referencias en el formato de `app.ai_agents.evaluacion`
  .local-ai/evaluacion/p4/manifiesto.json                fotos con sha256, fuente, autor y licencia
Las referencias se generan SIEMPRE como `ilustrativa`: los inventarios de P4 son anotaciones («estimado») de lo que se ve en
cada foto, sin verificación independiente. Para usar una como `verificada`, una persona debe revisarla y editarla a mano
(`nivel`, `verificada_por`, `fecha_verificacion`). Las tomas «i2» de P4 son recortes simulados de la toma 1 y las respuestas del caso 3
(contenido de las cajas) las declara el usuario: no se ven en la imagen (se marcan `no_visible_en_imagen`).

Uso:  python3 experiments/ai/evaluacion/preparar_p4.py [--rama origin/feature/productodemo] [--solo-listar]
No hace llamadas de red ni a ningún proveedor.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
BASE = "docs/p4-producto-demo/casos_demo"


def git(*args: str, binario: bool = False):
    r = subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, check=True)
    return r.stdout if binario else r.stdout.decode("utf-8")


def fuentes(rama: str) -> dict[tuple[str, str, str], dict]:
    """{(caso, grupo, tomaN): {pagina, autor, licencia}} a partir de FUENTES_FOTOS.md."""
    salida = {}
    for linea in git("show", f"{rama}:{BASE}/FUENTES_FOTOS.md").splitlines():
        m = re.match(r"\|\s*`fotos_originales/(c\d)/([\w-]+)/(i\d)/[^`]+`\s*\|\s*(\S+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|", linea)
        if m:
            salida[(m[1], m[2], m[3])] = {"pagina": m[4], "autor": m[5], "licencia": m[6], "derivacion": m[7]}
    return salida


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rama", default="origin/feature/productodemo")
    ap.add_argument("--solo-listar", action="store_true", help="no escribe nada; muestra lo que haría")
    a = ap.parse_args()
    commit = git("rev-parse", "--short", a.rama).strip()
    archivos = git("ls-tree", "-r", "--name-only", a.rama, BASE).splitlines()
    fotos = [f for f in archivos if "/fotos/" in f and f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    esperados = [f for f in archivos if "/esperados/" in f and f.endswith(".json")]
    print(f"{a.rama} @ {commit}: {len(fotos)} fotos y {len(esperados)} inventarios esperados")
    if a.solo_listar:
        return 0
    meta = fuentes(a.rama)
    destino_img, destino_ref = RAIZ / ".local-ai/images/p4", RAIZ / ".local-ai/evaluacion/p4"
    destino_ref.mkdir(parents=True, exist_ok=True)
    manifiesto = []
    for f in fotos:
        m = re.search(r"/fotos/(c\d)/([\w-]+)/([\w.-]+)$", f)
        if not m:
            continue
        caso, grupo, nombre = m.groups()
        datos = git("show", f"{a.rama}:{f}", binario=True)
        ruta = destino_img / caso / grupo / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)
        toma = re.search(r"-(i\d)-", nombre)
        info = meta.get((caso, grupo, toma[1] if toma else ""), {})
        manifiesto.append({"archivo": str(ruta.relative_to(RAIZ)), "sha256": hashlib.sha256(datos).hexdigest(), "bytes": len(datos),
                           "caso": caso, "grupo": grupo, "toma": toma[1] if toma else None, "rama": a.rama, "commit": commit, **info})
    for f in esperados:
        e = json.loads(git("show", f"{a.rama}:{f}"))
        ident = Path(f).stem
        toma2 = e.get("intento") == 2
        referencia = {
            "id": ident, "nivel": "ilustrativa",
            "foto": next((m["archivo"] for m in manifiesto if Path(m["archivo"]).name.startswith(ident.replace("_", "-") + "-f")), None),
            "fuente": f"{a.rama} @ {commit}: {f}", "escenario": e.get("_escenario"),
            "licencia": meta.get((ident[:2], e.get("grupo_id"), f"i{e.get('intento')}"), {}),
            "advertencias": [
                "Inventario ILUSTRATIVO de P4 (datos «estimado»): no es una referencia verificada.",
                *(["Toma simulada: recorte de la toma 1, no es una fotografía independiente."] if toma2 and ident.startswith("c1") else []),
                *(["El contenido de las cajas lo declara el usuario; no se ve en la imagen."] if ident.startswith("c3") and toma2 else []),
            ],
            "calidad_esperada": e.get("calidad"), "estado_esperado": e.get("estado"),
            "acciones_esperadas": [x.get("tipo") for x in e.get("acciones_requeridas", [])],
            "objetos": [{"nombre": o["nombre"], "categoria": o.get("categoria"), "cantidad": o["cantidad"],
                         "ambiguo": bool(o.get("requiere_revision")), "catalogo_id_p4": o.get("catalogo_id"),
                         **({"no_visible_en_imagen": True} if o.get("contenido") else {})} for o in e.get("objetos", [])],
        }
        (destino_ref / f"{ident}.json").write_text(json.dumps(referencia, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destino_ref / "manifiesto.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Fotos en {destino_img.relative_to(RAIZ)}/ ({len(manifiesto)}), referencias en {destino_ref.relative_to(RAIZ)}/ ({len(esperados)}).")
    print("Todas las referencias son ILUSTRATIVAS. Nada de esto se versiona (.local-ai/ está en .gitignore).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
