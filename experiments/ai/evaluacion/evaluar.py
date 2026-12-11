#!/usr/bin/env python3
"""Compara el resultado de un análisis con una referencia (AI-006). Reproducible, sin dependencias ni llamadas a ningún proveedor.

  python3 experiments/ai/evaluacion/evaluar.py --referencia .local-ai/evaluacion/p4/c1_sala-01_i1.json --resultado r.json --origen real

`--resultado` es el JSON que muestra el laboratorio («JSON completo») o la respuesta del agente. La procedencia (simulado/real/
desconocido) se DEDUCE de su `meta`; `--origen` es opcional y solo declarativo: si contradice la `meta` el script falla (código 2) y
declarar `real` no convierte nada en real. Las métricas (precisión, recall, exactitud de conteo) solo se calculan con procedencia
`real` y referencia `verificada`. Los metadatos son locales: no certifican autenticidad frente a quien edite el archivo.
"""

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "backend"))

from app.ai_agents.evaluacion import ProcedenciaContradictoria, ReferenciaInvalida, evaluar  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--referencia", required=True, type=Path)
    ap.add_argument("--resultado", required=True, type=Path)
    ap.add_argument("--origen", choices=["simulado", "real"], help="declarativo; debe coincidir con `meta` del resultado")
    a = ap.parse_args()
    try:
        resultado = json.loads(a.resultado.read_text(encoding="utf-8"))
        ref = json.loads(a.referencia.read_text(encoding="utf-8"))
        ev = evaluar(resultado, ref, origen=a.origen, incertidumbres=resultado.get("incertidumbres_detalle"))
    except (OSError, ValueError, ReferenciaInvalida, ProcedenciaContradictoria) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(ev.como_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
