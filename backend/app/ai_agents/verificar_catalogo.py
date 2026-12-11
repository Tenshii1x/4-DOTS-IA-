"""Comprobación funcional del enriquecimiento con el catálogo REAL de P2 (AI-008). Solo lectura. Sin llamadas a ningún proveedor de IA.

Ejecutar DENTRO del contenedor del backend (usa la base de datos de P2 con su propia configuración; este módulo nunca lee credenciales):

    docker compose exec backend python -m app.ai_agents.verificar_catalogo
    docker compose exec backend python -m app.ai_agents.verificar_catalogo --json
    docker compose exec backend python -m app.ai_agents.verificar_catalogo --simulado     # con el catálogo FICTICIO (sin PostgreSQL)
    docker compose exec backend python -m app.ai_agents.verificar_catalogo --diagnostico "Cama de perro"   # qué responde P2 y qué decide el agente

Qué ejecuta: los componentes reales del agente (`AgenteAnalisis`, la política de coincidencia, `evidencia.responder`) con un
proveedor GUIONADO y SIMULADO (devuelve las detecciones de cada caso, consumo cero) y el adaptador `AdaptadorCatalogoP2`, que usa
`buscar_objeto`, `enriquecer_objeto` y `listar_catalogo` de P2. Cada caso se lee con una sesión que se revierte (rollback): no escribe nada.
Código de salida: 0 si todo lo esperado se cumple; 1 si algún caso no; 2 si el catálogo no está disponible.
"""

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from app.ai_agents import enriquecimiento as enr
from app.ai_agents import evidencia as ev
from app.ai_agents.agents.analisis import AgenteAnalisis
from app.ai_agents.schemas.analisis import ConsumoProveedor, Deteccion, MetaEjecucion, RespuestaProvider, SolicitudAnalisis
from app.ai_agents.schemas.contrato import Calidad, MetodoRespuesta, ObjetoInventario, OrigenDato, PesoRango
from app.ai_agents.tools.base import BackendTools


class ProveedorGuionado:
    """Proveedor de IA SIMULADO que devuelve siempre las detecciones indicadas (no llama a nadie ni consume nada)."""

    nombre, modelo, simulado = "mock", "guion-ai008", True

    def __init__(self, detecciones: list[Deteccion]):
        self._detecciones = detecciones

    def analizar(self, solicitud: SolicitudAnalisis) -> RespuestaProvider:
        rid = f"guion-{solicitud.grupo_id}-{solicitud.intento}"
        consumo = ConsumoProveedor(request_id=rid, proveedor=self.nombre, modelo=self.modelo, tokens_entrada=0, tokens_salida=0,
                                   tokens_razonamiento=0, imagenes=0, costo_estimado_usd=Decimal(0), latencia_ms=0, estado="ok", simulado=True)
        meta = MetaEjecucion(simulado=True, proveedor=self.nombre, modelo=self.modelo, escenario="guion", request_id=rid)
        return RespuestaProvider(detecciones=self._detecciones, calidad=Calidad.OK, consumo=consumo, meta=meta)


def _d(nombre: str, cantidad: int = 1, categoria: str | None = None, cerrada: bool = False, contenido: str | None = None) -> Deteccion:
    return Deteccion(nombre=nombre, cantidad=cantidad, categoria=categoria, cerrada=cerrada, contenido=contenido)


@dataclass
class Caso:
    titulo: str
    detecciones: list[Deteccion] = field(default_factory=list)
    respuestas: list[tuple[MetodoRespuesta, str | None, float | None]] = field(default_factory=list)  # a la primera acción bloqueante/pendiente
    espera: str = ""
    verificar: Callable[[list[dict], list[str]], str | None] | None = None
    previo: ObjetoInventario | None = None  # línea con datos de la persona (sin pasar por el modelo)


def _linea(r: dict) -> str:
    return r["nombre"]


def _una(lineas: list[dict], **cond) -> str | None:
    if len(lineas) != 1:
        return f"se esperaba 1 línea y hay {len(lineas)}"
    for k, v in cond.items():
        valor = lineas[0].get(k)
        if callable(v):
            if not v(valor):
                return f"{k}={valor!r} no cumple lo esperado"
        elif valor != v:
            return f"{k}={valor!r}, se esperaba {v!r}"
    return None


CASOS: list[Caso] = [
    Caso("Sofá de tres plazas", [_d("Sofá de tres plazas", categoria="sala")], espera="exacta · sofa-3-plazas · medidas y peso del catálogo",
         verificar=lambda l, a: _una(l, catalogo_id="sofa-3-plazas", coincidencia="exacta", origen_peso="catalogo", origen_medidas="catalogo")),
    Caso("Sofá genérico (variante desconocida)", [_d("Sofá", categoria="sala")], espera="variante_ambigua · sin catalogo_id ni datos · pregunta confirmar_peso",
         verificar=lambda l, a: _una(l, catalogo_id=None, coincidencia="variante_ambigua", peso_unitario_kg=None, medidas_cm=None) or
         (None if "confirmar_peso" in a else "falta la pregunta de peso/variante")),
    Caso("Lámpara de pie", [_d("Lámpara de pie", categoria="sala")], espera="exacta · lampara-pie · datos del catálogo · sin preguntas",
         verificar=lambda l, a: _una(l, catalogo_id="lampara-pie", origen_peso="catalogo") or (None if not a else "no debería preguntar")),
    Caso("Televisor", [_d("Televisor", categoria="sala")], espera="aproximada (único modelo: 55 pulgadas) · television · datos del catálogo · a revisión",
         verificar=lambda l, a: _una(l, catalogo_id="television", origen_peso="catalogo", coincidencia="aproximada", requiere_revision=True)),
    Caso("Caja cerrada sin contenido", [_d("Caja cerrada", cerrada=True)], espera="medidas de caja del catálogo · peso desconocido (null) · pregunta de contenido",
         verificar=lambda l, a: _una(l, peso_unitario_kg=None, origen_peso="desconocido", origen_medidas="catalogo") or (None if "confirmar_contenido" in a else "falta confirmar_contenido")),
    Caso("Caja con ropa (la persona lo indica)", [_d("Caja cerrada", cerrada=True)], [(MetodoRespuesta.DESCRIPCION, "ropa", None)],
         "caja de ropa del catálogo · peso del catálogo · sin preguntas",
         lambda l, a: _una(l, origen_peso="catalogo", contenido="ropa", catalogo_id=lambda v: bool(v) and v.endswith("-ropa"))),
    Caso("Caja con libros (la persona lo indica)", [_d("Caja cerrada", cerrada=True)], [(MetodoRespuesta.DESCRIPCION, "libros", None)],
         "caja de libros del catálogo · peso del catálogo", lambda l, a: _una(l, origen_peso="catalogo", catalogo_id=lambda v: bool(v) and v.endswith("-libros"))),
    Caso("5 cajas con contenidos diferentes (reparto explícito)", [_d("Caja cerrada", cantidad=5, cerrada=True)],
         [(MetodoRespuesta.DESCRIPCION, "2 de ropa, 2 de libros y 1 de utensilios", None)],
         "3 líneas (2+2+1 = 5 cajas) · ropa, libros y cocina del catálogo",
         lambda l, a: None if len(l) == 3 and sum(x["cantidad"] for x in l) == 5 and [x["cantidad"] for x in l] == [2, 2, 1]
         and all(x["origen_peso"] == "catalogo" for x in l) else f"reparto inesperado: {[(x['cantidad'], x['catalogo_id']) for x in l]}"),
    Caso("5 cajas sin reparto explícito", [_d("Caja cerrada", cantidad=5, cerrada=True)], [(MetodoRespuesta.DESCRIPCION, "ropa y libros", None)],
         "NO se reparte: 1 línea de 5 cajas · peso desconocido · se pregunta el peso",
         lambda l, a: _una(l, cantidad=5, peso_unitario_kg=None) or (None if "confirmar_peso" in a else "falta confirmar_peso")),
    Caso("Objeto desconocido", [_d("Pecera de 200 litros")], espera="sin coincidencia · sin catalogo_id · sin dimensiones ni peso (null, nunca 0)",
         verificar=lambda l, a: _una(l, catalogo_id=None, peso_unitario_kg=None, medidas_cm=None, origen_peso="desconocido")),
    Caso("Peso manual de la persona que se conserva",
         previo=ObjetoInventario(id="obj-001", grupo_id="g", nombre="Lámpara de pie", categoria="sala", peso_unitario_kg=PesoRango(estimado=7.5), origen_peso=OrigenDato.USUARIO),
         espera="peso 7.5 · origen usuario (el catálogo no lo pisa); medidas del catálogo",
         verificar=lambda l, a: _una(l, origen_peso="usuario", origen_medidas="catalogo")),
    Caso("Caja con peso manual (contenido desconocido)", [_d("Caja cerrada", cerrada=True)], [(MetodoRespuesta.PESO_MANUAL, None, 12.5)],
         "peso 12.5 · origen usuario · contenido desconocido · SIGUE a revisión (el tamaño de caja es una suposición)",
         lambda l, a: _una(l, origen_peso="usuario", contenido=None, requiere_revision=True)),
    Caso("Coincidencia aproximada incompatible", [_d("Cama de perro")], espera="sin catalogo_id (incompatible o sin coincidencia) · sin medidas ni peso · a revisión · pregunta de peso; nunca una cama del catálogo",
         verificar=lambda l, a: _una(l, catalogo_id=None, peso_unitario_kg=None, medidas_cm=None, requiere_revision=True,
                                     coincidencia=lambda t: t in ("incompatible", "sin_coincidencia")) or (None if "confirmar_peso" in a else "falta confirmar_peso")),
]


def _fila(o: ObjetoInventario, coincidencia: enr.Coincidencia | None) -> dict:
    pm = o.peso_unitario_kg
    return {"nombre": o.nombre, "cantidad": o.cantidad, "catalogo_id": o.catalogo_id, "medidas_cm": list(o.medidas_cm) if o.medidas_cm else None,
            "origen_medidas": o.origen_medidas.value, "peso_unitario_kg": {"min": pm.min, "estimado": pm.estimado, "max": pm.max} if pm else None,
            "origen_peso": o.origen_peso.value, "contenido": o.contenido, "requiere_revision": o.requiere_revision,
            "coincidencia": coincidencia.tipo if coincidencia else None, "puntaje": coincidencia.puntaje if coincidencia else None,
            "motivo": coincidencia.motivo if coincidencia else ""}


def ejecutar_caso(caso: Caso, herramientas: BackendTools, n: int = 1) -> dict:
    """Corre un caso con los componentes reales. Devuelve líneas, acciones pendientes y el veredicto (None = cumple)."""
    if caso.previo is not None:
        objetos, coins, ok = enr.enriquecer_lote([caso.previo], herramientas)
        lineas = [_fila(o, c) for o, c in zip(objetos, coins)]
        acciones: list[str] = []
        estado = "—"
    else:
        agente = AgenteAnalisis(ProveedorGuionado(caso.detecciones), herramientas)
        cot, grupo = f"COT-V{n:03d}", f"grupo-{n}"
        resp = agente.analizar(SolicitudAnalisis(cotizacion_id=cot, grupo_id=grupo, intento=1, escenario="guion"))
        res = ev.incorporar_toma(None, resp, sha256="a" * 63 + str(n % 10))
        for metodo, texto, peso in caso.respuestas:
            pendiente = next((a for a in res.estado_grupo.acciones if metodo in a.metodos_permitidos), None)
            if pendiente is None:
                break
            res = ev.responder(res.estado_grupo, pendiente.id, metodo, texto, peso, herramientas=herramientas)
        e = res.estado_grupo
        lineas = [_fila(o, e.coincidencias.get(o.id or "")) for o in e.inventario]
        acciones = [a.tipo.value for a in e.acciones]
        estado = e.estado.value
    veredicto = caso.verificar(lineas, acciones) if caso.verificar else None
    return {"caso": caso.titulo, "espera": caso.espera, "estado": estado, "lineas": lineas, "acciones": acciones, "veredicto": veredicto}


def ejecutar(herramientas: BackendTools) -> list[dict]:
    salida = []
    lote = getattr(herramientas, "lote", None)
    for n, caso in enumerate(CASOS, start=1):
        try:
            salida.append(ejecutar_caso(caso, herramientas, n))
        except enr.CatalogoNoDisponible as exc:
            salida.append({"caso": caso.titulo, "espera": caso.espera, "estado": "catalogo_no_disponible", "lineas": [], "acciones": [], "veredicto": str(exc)})
    return salida


def barrido(herramientas: BackendTools, tipo_servicio: str = "mudanza") -> dict:
    """Barrido de TODOS los nombres y alias del catálogo (una lectura del índice, reutilizada en el lote). Para cada texto:

    - alias de VARIOS artículos → debe ser `variante_ambigua` (nunca se elige uno);
    - alias de UN artículo → debe resolver a ESE artículo; solo se tolera no resolver si es un genérico de varias variantes
      (`variante_ambigua` con ≥ 2 candidatos: «sofá», «mesa», «cama») o si el texto trae «?» (corrupción de tilde de las seeds actuales);
    - nunca otro artículo.
    """
    incorrectos, sin_resolver, genericos, total = [], [], 0, 0
    with (herramientas.lote() if hasattr(herramientas, "lote") else enr._nulo()):  # type: ignore[attr-defined]
        indice = herramientas.indice_catalogo(tipo_servicio)  # type: ignore[attr-defined]
        duenos: dict[str, set[str]] = {}
        for e in indice:
            for t in (e.nombre, *e.sinonimos):
                duenos.setdefault(enr._exacto(enr._reparar(t, t)), set()).add(e.id)
        for e in indice:
            for texto in dict.fromkeys((e.nombre, *e.sinonimos)):
                total += 1
                o, c = enr.enriquecer(ObjetoInventario(id="obj-001", nombre=texto), herramientas, tipo_servicio)
                propios = duenos.get(enr._exacto(enr._reparar(texto, texto)), {e.id})
                if len(propios) > 1:
                    if c.tipo != "variante_ambigua" or o.catalogo_id is not None:
                        incorrectos.append({"texto": texto, "esperado": "variante_ambigua", "obtenido": o.catalogo_id, "tipo": c.tipo, "compartido_por": sorted(propios)})
                elif o.catalogo_id not in (None, e.id):
                    incorrectos.append({"texto": texto, "esperado": e.id, "obtenido": o.catalogo_id, "tipo": c.tipo})
                elif o.catalogo_id is None:
                    if c.tipo == "variante_ambigua" and len(c.candidatos) >= 2:
                        genericos += 1
                    elif "?" not in texto:
                        sin_resolver.append({"texto": texto, "esperado": e.id, "obtenido": None, "tipo": c.tipo, "motivo": c.motivo})
    return {"total": total, "genericos_ambiguos": genericos, "incorrectos": incorrectos, "sin_resolver": sin_resolver}


def _peso(p: dict | None) -> str:
    return "—" if not p else f"{p['min']}/{p['estimado']}/{p['max']}"


def imprimir(resultados: list[dict], fuente: str, revisar: bool) -> None:
    print(f"Catálogo: {fuente} · Proveedor de IA: SIMULADO (sin llamadas, consumo 0) · Solo lectura\n")
    for r in resultados:
        print(f"■ {r['caso']}\n  Esperado: {r['espera']}\n  Estado del grupo: {r['estado']} · Acciones pendientes: {', '.join(r['acciones']) or 'ninguna'}")
        for ln in r["lineas"]:
            med = "x".join(f"{v:g}" for v in ln["medidas_cm"]) if ln["medidas_cm"] else "—"
            print(f"  - {ln['nombre']} ×{ln['cantidad']} | catalogo_id={ln['catalogo_id'] or '—'} | medidas_cm={med} ({ln['origen_medidas']}) | "
                  f"peso kg min/est/max={_peso(ln['peso_unitario_kg'])} ({ln['origen_peso']}) | contenido={ln['contenido'] or '—'} | "
                  f"coincidencia={ln['coincidencia'] or '—'}{'' if ln['puntaje'] is None else f' ({ln['puntaje']})'} | revisión={'sí' if ln['requiere_revision'] else 'no'}")
            if ln["motivo"]:
                print(f"      motivo: {ln['motivo']}")
        if revisar:
            print(f"  Resultado: {'OK' if r['veredicto'] is None else 'FALLA — ' + r['veredicto']}")
        print()
    if revisar:
        malos = [r for r in resultados if r["veredicto"] is not None]
        print(f"Resumen: {len(resultados) - len(malos)} de {len(resultados)} casos cumplen lo esperado.")


def diagnosticar(nombre: str, herramientas: BackendTools) -> int:
    """Solo lectura: qué devuelve `buscar_objeto` de P2 (sin interpretar), qué alias tiene ese artículo y qué decide la política."""
    try:
        crudo = herramientas.buscar_objeto(nombre)
        print(f"Consulta: «{nombre}»  ·  catálogo: {getattr(herramientas, 'ORIGEN', '?')}")
        if crudo is None:
            print("P2 (buscar_objeto): ninguna coincidencia confiable.")
        else:
            alias = herramientas.sinonimos_de(crudo.id) if hasattr(herramientas, "sinonimos_de") else None
            print(f"P2 (buscar_objeto): {crudo.id} «{crudo.nombre}» · coincidencia={crudo.coincidencia} · contenido={crudo.contenido}")
            print(f"Alias de ese artículo: {alias}")
            print(f"¿El nombre completo es un alias?: {enr._es_alias(nombre, crudo, alias)}")
        if hasattr(herramientas, "buscar_candidatos"):
            print("Candidatos (listar_catalogo): " + ", ".join(f"{c.id}({c.coincidencia})" for c in herramientas.buscar_candidatos(nombre)[:8]))
        o, c = enr.enriquecer(ObjetoInventario(id="obj-001", nombre=nombre), herramientas)
        print(f"Decisión del agente: {c.tipo} · catalogo_id={o.catalogo_id} · requiere_revision={o.requiere_revision}\n  motivo: {c.motivo}")
        return 0
    except enr.CatalogoNoDisponible as exc:
        print(f"Catálogo no disponible: {exc}")
        return 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AI-008: comprueba el enriquecimiento con el catálogo (solo lectura, sin IA real).")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    ap.add_argument("--simulado", action="store_true", help="usa el catálogo FICTICIO (FakeBackendTools); no consulta PostgreSQL")
    ap.add_argument("--barrido", action="store_true", help="comprueba todos los nombres y alias del catálogo (cada uno debe dar su artículo o quedar ambiguo)")
    ap.add_argument("--diagnostico", metavar="NOMBRE", help="muestra la respuesta CRUDA de P2 para un nombre, sus alias, los candidatos y la decisión del agente")
    args = ap.parse_args(argv)
    if args.simulado:
        from app.ai_agents.tools import FakeBackendTools

        herramientas: BackendTools = FakeBackendTools()
    else:
        from app.db import SessionLocal  # configuración de P2 (la del contenedor); aquí no se leen credenciales

        herramientas = enr.AdaptadorCatalogoP2(fabrica=SessionLocal)
    if args.diagnostico:
        return diagnosticar(args.diagnostico, herramientas)
    if args.barrido:
        try:
            r = barrido(herramientas)
        except enr.CatalogoNoDisponible as exc:
            print(f"Catálogo no disponible: {exc}")
            return 2
        print(f"Barrido: {r['total']} nombres/alias · {r['genericos_ambiguos']} genéricos pendientes de aclaración · "
              f"{len(r['incorrectos'])} asignaciones incorrectas · {len(r['sin_resolver'])} sin resolver sin justificación")
        for x in (*r["incorrectos"], *r["sin_resolver"]):
            print("  -", json.dumps(x, ensure_ascii=False))
        return 0 if not r["incorrectos"] and not r["sin_resolver"] else 1
    resultados = ejecutar(herramientas)
    if args.json:
        print(json.dumps({"catalogo": herramientas.ORIGEN, "casos": resultados}, ensure_ascii=False, indent=2))
    else:
        imprimir(resultados, "SIMULADO (ficticio)" if args.simulado else "PostgreSQL (P2)", revisar=not args.simulado)
    if any(r["estado"] == "catalogo_no_disponible" for r in resultados):
        return 2
    return 0 if args.simulado or all(r["veredicto"] is None for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
