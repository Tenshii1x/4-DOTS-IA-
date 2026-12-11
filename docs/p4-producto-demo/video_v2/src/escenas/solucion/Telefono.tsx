import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { REBOTE, ip, pulso } from "./util";

const W = 442; // pantalla
const H = 932;
const FOTO = staticFile("solucion/sala.jpg");
const ICONO = staticFile("marca/cotiza_carga_icono.svg");
const NARANJA = "#FF9B5C";
const VERDE = "#2EE6A6";
const MARINO = "#13213C";
const CREMA = "#F4F1EA";

// Recuadros de detección en píxeles de la foto original (1600×1068).
const DETECCIONES = [
  { nombre: "Sofá", caja: [690, 662, 1540, 1066], t: 8.9 },
  { nombre: "Televisor", caja: [180, 398, 546, 626], t: 9.15 },
  { nombre: "Mueble de TV", caja: [38, 700, 596, 1056], t: 9.4 },
  { nombre: "Escritorio", caja: [588, 612, 830, 826], t: 9.65 },
  { nombre: "Silla", caja: [704, 628, 844, 792], t: 9.9 },
] as const;

const BarraEstado: React.FC<{ readonly oscuro?: boolean }> = ({ oscuro }) => (
  <div
    style={{
      position: "absolute",
      top: 0,
      left: 0,
      right: 0,
      height: 56,
      padding: "18px 34px 0",
      display: "flex",
      justifyContent: "space-between",
      fontFamily: FUENTE_TEXTO,
      fontWeight: 600,
      fontSize: 17,
      color: oscuro ? MARINO : "#fff",
      zIndex: 20,
    }}
  >
    <span>9:41</span>
    <span style={{ letterSpacing: 2 }}>▮▮▮ ◖▮</span>
  </div>
);

// ---------- 0–4 s · pantalla de inicio ----------
const ICONOS_FALSOS = [
  "#5B7CFA", "#EF5B8A", "#35C0A0", "#F5C542",
  "#8E6CEF", "#3FA7F2", "#F08A5D", "#6EC96E",
  "#E0586C", "#4C5B7A", "#2FB5C9", "#B07BDB",
];
const ICONO_X = 175; // centro del ícono de la app en la pantalla
const ICONO_Y = 430;

const Inicio: React.FC<{ readonly s: number }> = ({ s }) => {
  const celdas: React.ReactNode[] = [];
  let k = 0;
  for (let fila = 0; fila < 5; fila++) {
    for (let col = 0; col < 4; col++) {
      const x = 36 + 92.5 * col + 6;
      const y = 120 + 130 * fila;
      if (fila === 2 && col === 1) continue;
      if (fila === 4) continue;
      const color = ICONOS_FALSOS[k % ICONOS_FALSOS.length];
      k++;
      celdas.push(
        <div key={`${fila}-${col}`} style={{ position: "absolute", left: x, top: y, width: 80 }}>
          <div
            style={{
              width: 80,
              height: 80,
              borderRadius: 22,
              background: `linear-gradient(145deg, ${color}, ${color}AA)`,
              opacity: ip(s, [0.2 + k * 0.04, 0.7 + k * 0.04], [0, 0.55]),
              scale: ip(s, [0.2 + k * 0.04, 0.7 + k * 0.04], [0.7, 1]),
            }}
          />
          <div
            style={{
              margin: "10px auto 0",
              width: 44,
              height: 7,
              borderRadius: 4,
              background: "rgba(255,255,255,0.28)",
              opacity: ip(s, [0.4, 0.9], [0, 1]),
            }}
          />
        </div>,
      );
    }
  }
  const aparece = ip(s, [1.0, 1.7], [0, 1], REBOTE);
  const presion = pulso(s, 3.0, 3.3);
  const brillo = pulso(s, 1.7, 2.9) * 0.5 + 0.5;
  const ondaR = ip(s, [3.0, 3.5], [10, 120]);
  const ondaO = ip(s, [3.0, 3.5], [0.5, 0]);
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 70% 18%, #2D5AA8 0%, #1A3566 38%, ${MARINO} 100%)`,
      }}
    >
      <BarraEstado />
      <div style={{ position: "absolute", top: 70, left: 0, right: 0, textAlign: "center", color: "#fff", fontFamily: FUENTE_TITULO, fontWeight: 500, fontSize: 18, opacity: 0.8 }}>
        Jueves 11 de diciembre
      </div>
      {celdas}
      {/* ícono de la app */}
      <div style={{ position: "absolute", left: ICONO_X - 54, top: ICONO_Y - 54 - 14, width: 108, textAlign: "center" }}>
        <div
          style={{
            position: "relative",
            width: 108,
            height: 108,
            scale: (0.3 + 0.7 * aparece) * (1 - presion * 0.1),
            opacity: aparece,
            filter: `drop-shadow(0 0 ${28 * brillo}px rgba(255,155,92,${0.6 * brillo}))`,
          }}
        >
          <Img src={ICONO} style={{ width: 108, height: 108, borderRadius: 28 }} />
        </div>
        <div
          style={{
            marginTop: 12,
            marginLeft: -20,
            width: 148,
            fontFamily: FUENTE_TEXTO,
            fontWeight: 700,
            fontSize: 20,
            color: "#fff",
            opacity: ip(s, [1.4, 1.9], [0, 1]),
          }}
        >
          Cotiza Carga
        </div>
      </div>
      {/* toque */}
      <div
        style={{
          position: "absolute",
          left: ICONO_X - ondaR,
          top: ICONO_Y - 14 - ondaR,
          width: ondaR * 2,
          height: ondaR * 2,
          borderRadius: "50%",
          border: "3px solid rgba(255,255,255,0.9)",
          opacity: ondaO,
        }}
      />
      {/* dock */}
      <div
        style={{
          position: "absolute",
          left: 24,
          right: 24,
          bottom: 28,
          height: 104,
          borderRadius: 38,
          background: "rgba(255,255,255,0.14)",
        }}
      />
    </AbsoluteFill>
  );
};

// ---------- 4–8.5 s · cámara ----------
const Camara: React.FC<{ readonly s: number }> = ({ s }) => {
  const zoom = ip(s, [4, 8.4], [1.06, 1.16], (t) => t);
  const presion = pulso(s, 6.0, 6.25);
  const flash = s < 6.05 ? 0 : ip(s, [6.05, 6.12], [0, 1]) * (1 - ip(s, [6.12, 6.6], [0, 1]));
  const hint = ip(s, [4.5, 5.0], [0, 1]) * (1 - ip(s, [5.9, 6.1], [0, 1]));
  const miniatura = ip(s, [6.7, 7.1], [0, 1], REBOTE);
  const toast = ip(s, [6.9, 7.2], [0, 1]) * (1 - ip(s, [8.0, 8.4], [0, 1]));
  const enfoque = ip(s, [5.0, 5.4], [1.25, 1], REBOTE) * ip(s, [5.0, 5.2], [0, 1]) ;
  const esquina = (pos: React.CSSProperties): React.ReactNode => (
    <div style={{ position: "absolute", width: 44, height: 44, borderColor: "rgba(255,255,255,0.9)", borderStyle: "solid", borderWidth: 0, ...pos }} />
  );
  return (
    <AbsoluteFill style={{ background: "#000", overflow: "hidden" }}>
      <Img
        src={FOTO}
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: W,
          height: H - 190,
          objectFit: "cover",
          objectPosition: "58% 50%",
          scale: zoom,
          filter: "brightness(1.02)",
        }}
      />
      <BarraEstado />
      {/* barra superior */}
      <div style={{ position: "absolute", top: 62, left: 24, right: 24, display: "flex", justifyContent: "space-between", alignItems: "center", fontFamily: FUENTE_TEXTO, fontWeight: 600, color: "#fff", fontSize: 18 }}>
        <div style={{ width: 44, height: 44, borderRadius: 22, background: "rgba(0,0,0,0.4)", display: "flex", alignItems: "center", justifyContent: "center" }}>✕</div>
        <div style={{ padding: "9px 18px", borderRadius: 22, background: "rgba(0,0,0,0.4)" }}>Foto 1 · Sala</div>
        <div style={{ width: 44, height: 44, borderRadius: 22, background: "rgba(0,0,0,0.4)", display: "flex", alignItems: "center", justifyContent: "center" }}>⚡</div>
      </div>
      {/* guías */}
      <div style={{ position: "absolute", left: 40, right: 40, top: 170, bottom: 330, opacity: 0.9 }}>
        {esquina({ left: 0, top: 0, borderLeftWidth: 4, borderTopWidth: 4, borderTopLeftRadius: 14 })}
        {esquina({ right: 0, top: 0, borderRightWidth: 4, borderTopWidth: 4, borderTopRightRadius: 14 })}
        {esquina({ left: 0, bottom: 0, borderLeftWidth: 4, borderBottomWidth: 4, borderBottomLeftRadius: 14 })}
        {esquina({ right: 0, bottom: 0, borderRightWidth: 4, borderBottomWidth: 4, borderBottomRightRadius: 14 })}
      </div>
      <div
        style={{
          position: "absolute",
          left: 90,
          top: 300,
          width: 90,
          height: 90,
          border: `2px solid ${NARANJA}`,
          borderRadius: 10,
          opacity: enfoque * (1 - ip(s, [5.7, 5.9], [0, 1])),
          scale: ip(s, [5.0, 5.4], [1.3, 1]),
        }}
      />
      <div style={{ position: "absolute", top: 118, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: hint }}>
        <div style={{ padding: "9px 20px", borderRadius: 22, background: "rgba(19,33,60,0.72)", color: "#fff", fontFamily: FUENTE_TEXTO, fontWeight: 500, fontSize: 17 }}>
          Encuadra lo que vas a mudar
        </div>
      </div>
      {/* controles inferiores */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 190, background: "#0A0F1C" }}>
        <div style={{ position: "absolute", left: 40, top: 62, width: 64, height: 64, borderRadius: 16, background: "#222B3F", overflow: "hidden", border: "2px solid rgba(255,255,255,0.25)" }}>
          <Img src={FOTO} style={{ width: "100%", height: "100%", objectFit: "cover", opacity: miniatura, scale: 0.7 + 0.3 * miniatura }} />
        </div>
        <div style={{ position: "absolute", left: W / 2 - 48, top: 47, width: 96, height: 96, borderRadius: 48, border: "5px solid #fff", display: "flex", alignItems: "center", justifyContent: "center" }}>
          <div style={{ width: 74, height: 74, borderRadius: 37, background: presion > 0.05 ? NARANJA : "#fff", scale: 1 - presion * 0.18 }} />
        </div>
        <div style={{ position: "absolute", right: 40, top: 62, width: 64, height: 64, borderRadius: 32, background: "#222B3F", color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 28 }}>⟲</div>
      </div>
      <div style={{ position: "absolute", top: 120, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: toast }}>
        <div style={{ padding: "11px 22px", borderRadius: 26, background: VERDE, color: MARINO, fontFamily: FUENTE_TEXTO, fontWeight: 700, fontSize: 19 }}>
          ✓ Foto guardada
        </div>
      </div>
    <AbsoluteFill style={{ background: "#fff", opacity: flash * .45 }} />
    </AbsoluteFill>
  );
};

// ---------- 8–12 s · análisis y cotización ----------
const Analisis: React.FC<{ readonly s: number }> = ({ s }) => {
  const FW = 410;
  const FH = 274;
  const k = FW / 1600;
  const barrido = ip(s, [8.2, 9.2], [0, FH], (t) => t);
  const barridoOp = ip(s, [8.2, 8.35], [0, 1]) * (1 - ip(s, [9.1, 9.4], [0, 1]));
  const tarjeta = ip(s, [10.0, 10.6], [0, 1], (t) => 1 - Math.pow(1 - t, 3));
  const presion = pulso(s, 11.65, 11.95);
  const hecho = s > 12.0;
  const onda = ip(s, [11.65, 12.3], [0, 1]);
  const contados = DETECCIONES.filter((d) => s >= d.t).length;
  return (
    <AbsoluteFill style={{ background: "#F6F3EC" }}>
      <BarraEstado oscuro />
      <div style={{ position: "absolute", top: 64, left: 26, right: 26, display: "flex", alignItems: "center", gap: 12, fontFamily: FUENTE_TITULO, fontWeight: 700, color: MARINO, fontSize: 26 }}>
        <Img src={ICONO} style={{ width: 38, height: 38, borderRadius: 10 }} />
        {s < 9.9 ? "Analizando tu foto" : "Tu cotización"}
      </div>
      {/* foto con detecciones */}
      <div style={{ position: "absolute", top: 124, left: 16, width: FW + 0, height: FH, borderRadius: 22, overflow: "hidden", boxShadow: "0 10px 28px rgba(19,33,60,0.22)", opacity: ip(s, [7.9, 8.3], [0, 1]) }}>
        <Img src={FOTO} style={{ width: FW, height: FH, objectFit: "cover" }} />
        <div style={{ position: "absolute", inset: 0, background: "rgba(19,33,60,0.18)" }} />
        <div style={{ position: "absolute", left: 0, right: 0, top: barrido - 40, height: 80, opacity: barridoOp, background: `linear-gradient(180deg, transparent, ${VERDE}66, transparent)` }} />
        <div style={{ position: "absolute", left: 0, right: 0, top: barrido, height: 3, opacity: barridoOp, background: VERDE, boxShadow: `0 0 16px ${VERDE}` }} />
        {DETECCIONES.map((d) => {
          const [x1, y1, x2, y2] = d.caja;
          const a = ip(s, [d.t, d.t + 0.3], [0, 1], REBOTE);
          const arriba = y1 * k < 22 || d.nombre === "Silla";
          return (
            <div
              key={d.nombre}
              style={{
                position: "absolute",
                left: x1 * k,
                top: y1 * k,
                width: (x2 - x1) * k,
                height: (y2 - y1) * k,
                border: `2.5px solid ${VERDE}`,
                borderRadius: 6,
                background: `${VERDE}1F`,
                opacity: Math.min(1, a),
                scale: 0.9 + 0.1 * a,
              }}
            >
              <div
                style={{
                  position: "absolute",
                  left: d.nombre === "Sofá" ? 112 : -2,
                  top: d.nombre === "Silla" ? (y2 - y1) * k + 1 : arriba ? 2 : -22,
                  padding: "2px 7px",
                  background: VERDE,
                  color: MARINO,
                  fontFamily: FUENTE_TEXTO,
                  fontWeight: 700,
                  fontSize: 15,
                  borderRadius: 5,
                  whiteSpace: "nowrap",
                }}
              >
                {d.nombre}
              </div>
            </div>
          );
        })}
      </div>
      {/* contador de objetos */}
      <div style={{ position: "absolute", top: 410, left: 16, right: 16, display: "flex", alignItems: "center", gap: 10, fontFamily: FUENTE_TEXTO, fontWeight: 600, fontSize: 18, color: MARINO, opacity: ip(s, [8.6, 9.0], [0, 1]) }}>
        <span style={{ padding: "6px 14px", borderRadius: 20, background: MARINO, color: VERDE, fontWeight: 700 }}>
          {contados} objetos
        </span>
        <span style={{ opacity: 0.6 }}>{s < 10.1 ? "detectados…" : "detectados"}</span>
      </div>
      {/* tarjeta de cotización */}
      <div
        style={{
          position: "absolute",
          left: 16,
          right: 16,
          top: 462,
          padding: "24px 26px",
          borderRadius: 28,
          background: "#fff",
          boxShadow: "0 18px 44px rgba(19,33,60,0.18)",
          opacity: tarjeta,
          translate: `0 ${(1 - tarjeta) * 90}px`,
          fontFamily: FUENTE_TEXTO,
          color: MARINO,
        }}
      >
        <div style={{ fontSize: 15, fontWeight: 700, letterSpacing: "0.14em", color: "#7A8399" }}>TE RECOMENDAMOS</div>
        <div style={{ marginTop: 10, display: "flex", alignItems: "center", gap: 14 }}>
          <Img src={ICONO} style={{ width: 52, height: 52, borderRadius: 14 }} />
          <div>
            <div style={{ fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 30, lineHeight: 1.05 }}>Camioneta 10 pies</div>
            <div style={{ marginTop: 4, fontSize: 19, fontWeight: 500, color: "#55607A" }}>1 ayudante</div>
          </div>
        </div>
        <div style={{ margin: "18px 0 0", height: 1, background: "#E6E1D6" }} />
        <div style={{ marginTop: 16, display: "flex", alignItems: "baseline", gap: 12 }}>
          <span style={{ fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 46, color: MARINO }}>US$ 250–330</span>
        </div>
        <div style={{ marginTop: 2, fontSize: 18, color: "#7A8399", fontWeight: 500 }}>(estimado)</div>
      </div>
      {s >= 11.12 ? (
        <div style={{ position: "absolute", top: 749, left: 16, right: 16, background: "#D6F6EE", borderRadius: 16, padding: "12px 18px", fontFamily: FUENTE_TEXTO, fontSize: 21, fontWeight: 700, color: MARINO, opacity: ip(s, [11.12, 11.28], [0, 1]) }}>
          ✓ PDF de cotización listo
        </div>
      ) : null}
      {/* botón */}
      <div
        style={{
          position: "absolute",
          left: 16,
          right: 16,
          bottom: 46,
          height: 78,
          borderRadius: 26,
          background: hecho ? VERDE : NARANJA,
          color: MARINO,
          fontFamily: FUENTE_TITULO,
          fontWeight: 700,
          fontSize: 28,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          scale: (1 - presion * 0.06) * (0.92 + 0.08 * tarjeta),
          opacity: tarjeta,
          boxShadow: `0 12px 28px ${hecho ? "rgba(46,230,166,0.4)" : "rgba(255,155,92,0.45)"}`,
          overflow: "hidden",
        }}
      >
        {hecho ? "✓ Camión pedido" : "Pedir camión"}
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "50%",
            width: onda * 520,
            height: onda * 520,
            marginLeft: -onda * 260,
            marginTop: -onda * 260,
            borderRadius: "50%",
            background: "rgba(255,255,255,0.45)",
            opacity: onda > 0 && onda < 1 ? 1 - onda : 0,
          }}
        />
      </div>
    </AbsoluteFill>
  );
};

const LEYENDAS = [
  { desde: 0, texto: "Cotiza Carga", detalle: "Tu mudanza empieza con una foto." },
  { desde: 3.4, texto: "Fotografía tu mudanza", detalle: "Encuadra lo que quieres mover." },
  { desde: 7.7, texto: "El agente revisa la foto", detalle: "Reconoce los objetos y pregunta lo que falta." },
  { desde: 9.9, texto: "Revisa tu cotización", detalle: "Volumen y peso estimados, camión, ayudantes y rango de precio." },
  { desde: 11.12, texto: "Genera el PDF", detalle: "Guarda la cotización para compartirla." },
  { desde: 11.55, texto: "Pide el camión", detalle: "Con el plan de carga listo." },
];

export const Telefono: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  // Los hitos del teléfono siguen las frases de la locución de este bloque.
  const s = interpolate(t, [0, 2.35, 3.68, 7.96, 13.18, 14.18, 15.6], [0, 3.4, 7.7, 9.9, 11.12, 11.65, 13.2], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const leyenda = [...LEYENDAS].reverse().find((l) => s >= l.desde) ?? LEYENDAS[0];

  const entra = ip(s, [0, 1.1], [0, 1], (t) => 1 - Math.pow(1 - t, 4));
  const dolly = ip(s, [0, 13.2], [0, 1]);

  // Cambios de pantalla
  const verCamara = ip(s, [3.4, 4.1], [0, 1], (t) => t);
  const verAnalisis = ip(s, [7.68, 7.88], [0, 1], (t) => t);
  // el ícono se expande hasta llenar la pantalla
  const exp = ip(s, [3.4, 4.1], [0, 1]);
  const clip = `inset(${(1 - exp) * (ICONO_Y - 14 - 40)}px ${(1 - exp) * (W - ICONO_X - 40)}px ${(1 - exp) * (H - ICONO_Y + 14 - 40)}px ${(1 - exp) * (ICONO_X - 40)}px round ${20 + exp * 40}px)`;

  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 122, top: 278, color: NARANJA, fontFamily: FUENTE_TEXTO, fontSize: 24, fontWeight: 700, letterSpacing: ".16em" }}>DE LA FOTO AL CAMIÓN</div>
      <div style={{ position: "absolute", left: 122, top: 350, width: 840 }}>
        <div style={{ fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 115, lineHeight: 1.02, letterSpacing: "-.04em", color: CREMA }}>{leyenda.texto}</div>
        <p style={{ fontFamily: FUENTE_TEXTO, fontSize: 40, color: "#CFD9E9", maxWidth: 740, lineHeight: 1.28 }}>{leyenda.detalle}</p>
      </div>
      {/* celular */}
      <div
        style={{
          position: "absolute",
          left: 1200,
          top: 0,
          width: W + 28,
          height: H + 28,
          marginTop: 540 - (H + 28) / 2,
          opacity: entra,
          transform: `translate(${-dolly * 35}px, ${(1 - entra) * 380}px) rotate(${(1 - entra) * 5}deg) scale(${.97 + dolly * .07})`,
          borderRadius: 78,
          background: "linear-gradient(145deg, #2B3550, #0B1222)",
          padding: 14,
          boxShadow: "0 50px 120px rgba(0,0,0,0.55), 0 0 0 2px rgba(255,255,255,0.08) inset",
        }}
      >
        <div style={{ position: "relative", width: W, height: H, borderRadius: 64, overflow: "hidden", background: "#000" }}>
          <Inicio s={s} />
          {verCamara > 0 ? (
            <AbsoluteFill style={{ clipPath: clip, opacity: verCamara }}>
              <Camara s={s} />
            </AbsoluteFill>
          ) : null}
          {verAnalisis > 0 ? (
            <AbsoluteFill style={{ opacity: verAnalisis }}>
              <Analisis s={s} />
            </AbsoluteFill>
          ) : null}
          {/* isla */}
          <div style={{ position: "absolute", top: 12, left: W / 2 - 56, width: 112, height: 32, borderRadius: 16, background: "#000", zIndex: 30 }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};
