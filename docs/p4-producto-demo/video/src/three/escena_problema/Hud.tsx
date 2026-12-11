import React from "react";
import { Easing, random, spring } from "remotion";
import { PerspectiveCamera, Vector3 } from "three";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { CAMION_X, CAMION_Z, GOLPES_VIAJE, PISO_FURGON, camaraEn, camionAMundo, seg, type V3 } from "./linea";

export const ROJO = "#E5484D";
export const NARANJA = "#FF9B5C";
export const VERDE = "#2EE6A6";
export const CREMA = "#F4F1EA";
export const MARINO_PROF = "#0B1428";

// Proyecta un punto del mundo a píxeles con la misma cámara de la escena 3D.
export const aPantalla = (p: V3, t: number, w = 1920, h = 1080): { x: number; y: number } => {
  const c = camaraEn(t);
  const cam = new PerspectiveCamera(c.fov, w / h, 0.05, 120);
  cam.position.set(...c.pos);
  cam.lookAt(...c.mira);
  cam.updateMatrixWorld();
  cam.updateProjectionMatrix();
  const v = new Vector3(...p).project(cam);
  return { x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h };
};

const ventana = (t: number, a: number, b: number, c: number, d: number) =>
  seg(t, a, b) * (1 - seg(t, c, d));

// ---------- 0–5 s: signos de pregunta sobre la cabeza de la persona
export const Dudas: React.FC<{ readonly t: number }> = ({ t }) => {
  const base = aPantalla([-0.95, 2.1, 1.3], t);
  const op = ventana(t, 0.7, 1.2, 4.0, 4.7);
  if (op <= 0) return null;
  return (
    <>
      {[0, 1, 2].map((i) => {
        const ini = 0.8 + i * 0.55;
        const k = seg(t, ini, ini + 0.5, Easing.out(Easing.back(2.2)));
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: base.x + (i - 1) * 74,
              top: base.y - 34 - (i === 1 ? 52 : 0) + Math.sin(t * 3 + i) * 7,
              transform: `translate(-50%, -50%) scale(${k}) rotate(${(i - 1) * 10}deg)`,
              fontFamily: FUENTE_TITULO,
              fontWeight: 700,
              fontSize: 96,
              color: i === 1 ? NARANJA : CREMA,
              opacity: op,
              textShadow: "0 6px 24px rgba(0,0,0,0.45)",
            }}
          >
            ?
          </div>
        );
      })}
    </>
  );
};

// ---------- 5–13 s: contador de viajes, reloj y costo
export const ContadorViajes: React.FC<{ readonly t: number; readonly frame: number; readonly fps: number }> = ({
  t,
  frame,
  fps,
}) => {
  const visible = ventana(t, 4.5, 5.0, 13.0, 13.6);
  if (visible <= 0) return null;
  const idx = GOLPES_VIAJE.filter((g) => t >= g).length; // 1, 2 o 3
  const golpe = idx > 0 ? GOLPES_VIAJE[idx - 1] : 99;
  const dt = t - golpe;
  const escala = idx > 0 ? spring({ frame: Math.round(dt * fps), fps, config: { damping: 7, stiffness: 240, mass: 0.6 } }) : 0;
  const sacude = dt >= 0 && dt < 0.5 ? Math.sin(dt * 60) * (1 - dt / 0.5) * 9 : 0;
  const rojo = seg(t, 8.8, 12.5);
  const color = rojo > 0.5 ? ROJO : NARANJA;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: visible, transform: `translate(${sacude}px, ${-sacude * 0.4}px)` }}>
      {/* Viaje N */}
      <div style={{ position: "absolute", left: 110, top: 70, display: "flex", flexDirection: "column", gap: 4 }}>
        <div style={{ fontFamily: FUENTE_TEXTO, fontWeight: 700, fontSize: 40, letterSpacing: "0.28em", color: CREMA, opacity: 0.8 }}>
          VIAJE
        </div>
        <div style={{ display: "flex", alignItems: "flex-end", gap: 34 }}>
          <div
            style={{
              fontFamily: FUENTE_TITULO,
              fontWeight: 700,
              fontSize: 260,
              lineHeight: 0.85,
              color,
              transform: `scale(${0.4 + escala * 0.6})`,
              transformOrigin: "0% 100%",
              textShadow: "0 10px 40px rgba(0,0,0,0.5)",
            }}
          >
            {Math.max(1, idx)}
          </div>
          <div style={{ display: "flex", gap: 14, paddingBottom: 18 }}>
            {[1, 2, 3].map((n) => (
              <React.Fragment key={n}>
                <div
                  style={{
                    width: 62,
                    height: 62,
                    borderRadius: 31,
                    border: `4px solid ${n <= idx ? color : "rgba(244,241,234,0.3)"}`,
                    background: n <= idx ? color : "transparent",
                    color: n <= idx ? MARINO_PROF : "rgba(244,241,234,0.4)",
                    fontFamily: FUENTE_TITULO,
                    fontWeight: 700,
                    fontSize: 32,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  {n}
                </div>
                {n < 3 ? (
                  <div style={{ alignSelf: "center", color: "rgba(244,241,234,0.5)", fontFamily: FUENTE_TITULO, fontSize: 36 }}>→</div>
                ) : null}
              </React.Fragment>
            ))}
          </div>
        </div>
      </div>
      <Reloj t={t} />
      <Costo t={t} frame={frame} />
    </div>
  );
};

const Reloj: React.FC<{ readonly t: number }> = ({ t }) => {
  const tt = Math.max(0, t - 4.7);
  const min = tt * (180 + 110 * tt); // acelera
  const hora = min / 12;
  const R = 105;
  return (
    <svg width={260} height={260} viewBox="-130 -130 260 260" style={{ position: "absolute", right: 130, top: 62 }}>
      <circle r={R + 10} fill={MARINO_PROF} opacity={0.82} />
      <circle r={R} fill="none" stroke={CREMA} strokeWidth={8} />
      {Array.from({ length: 12 }, (_, i) => (
        <line
          key={i}
          x1={0}
          y1={-R + 10}
          x2={0}
          y2={-R + (i % 3 === 0 ? 28 : 20)}
          stroke={CREMA}
          strokeWidth={i % 3 === 0 ? 7 : 4}
          transform={`rotate(${i * 30})`}
        />
      ))}
      <line x1={0} y1={8} x2={0} y2={-52} stroke={NARANJA} strokeWidth={10} strokeLinecap="round" transform={`rotate(${hora})`} />
      <line x1={0} y1={12} x2={0} y2={-80} stroke={CREMA} strokeWidth={6} strokeLinecap="round" transform={`rotate(${min})`} />
      <circle r={9} fill={NARANJA} />
    </svg>
  );
};

const Costo: React.FC<{ readonly t: number; readonly frame: number }> = ({ t, frame }) => {
  const sube = seg(t, 4.8, 11.8);
  const bloqueado = t >= 11.9;
  const tono = sube > 0.55 ? ROJO : NARANJA;
  const digitos = [0, 1, 2, 3].map((i) => {
    const activo = i >= 3 - Math.floor(sube * 3.99);
    if (!activo) return "0";
    return String(Math.floor(random(`costo-${i}-${Math.floor(frame / 2)}`) * 10));
  });
  const temblor = bloqueado ? Math.sin(frame * 1.7) * 3 : 0;
  return (
    <div
      style={{
        position: "absolute",
        right: 130,
        top: 345,
        width: 260,
        display: "flex",
        justifyContent: "center",
        alignItems: "baseline",
        gap: 10,
        fontFamily: FUENTE_TITULO,
        fontWeight: 700,
        color: tono,
        transform: `translateX(${temblor}px)`,
        textShadow: "0 8px 30px rgba(0,0,0,0.55)",
      }}
    >
      <span style={{ fontSize: 46, color: CREMA, opacity: 0.85 }}>US$</span>
      <span style={{ fontSize: 84, letterSpacing: "0.02em" }}>{bloqueado ? "???" : digitos.join("")}</span>
    </div>
  );
};

// ---------- 13–22 s: etiqueta anclada al espacio vacío
export const EtiquetaVacio: React.FC<{ readonly t: number; readonly fps: number; readonly frame: number }> = ({
  t,
  fps,
  frame,
}) => {
  const ini = 15.6;
  const k = spring({ frame: Math.round((t - ini) * fps), fps, config: { damping: 12, stiffness: 160 } });
  const fuera = 1 - seg(t, 20.0, 20.5);
  if (t < ini || fuera <= 0) return null;
  const ancla = aPantalla(camionAMundo([-0.95, PISO_FURGON + 1.0, 0]), t);
  void frame;
  return (
    <div style={{ position: "absolute", left: 0, top: 0, opacity: fuera }}>
      <div
        style={{
          position: "absolute",
          left: ancla.x - 520,
          top: ancla.y - 190,
          transform: `scale(${k})`,
          transformOrigin: "100% 100%",
          background: ROJO,
          color: "#fff",
          fontFamily: FUENTE_TITULO,
          fontWeight: 700,
          fontSize: 52,
          padding: "14px 28px",
          borderRadius: 16,
          whiteSpace: "nowrap",
          boxShadow: "0 14px 40px rgba(0,0,0,0.45)",
        }}
      >
        Espacio desperdiciado
      </div>
      <svg width={1920} height={1080} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
        <line
          x1={ancla.x - 40}
          y1={ancla.y - 120}
          x2={ancla.x}
          y2={ancla.y}
          stroke={ROJO}
          strokeWidth={6}
          strokeLinecap="round"
          opacity={k}
        />
        <circle cx={ancla.x} cy={ancla.y} r={12 * k} fill={ROJO} />
      </svg>
    </div>
  );
};

// ---------- Tarjetas con los pasos del bloque
const Icono: React.FC<{ readonly i: number }> = ({ i }) => {
  const p = { fill: "none", stroke: NARANJA, strokeWidth: 5, strokeLinecap: "round", strokeLinejoin: "round" } as const;
  return (
    <svg width={76} height={76} viewBox="0 0 64 64">
      {i === 0 ? (
        <>
          <path d="M16 6h22l12 12v40H16z" {...p} />
          <path d="M38 6v12h12" {...p} />
          <path d="M26 30c0-6 12-6 12 0 0 5-6 5-6 11" {...p} />
          <circle cx={32} cy={49} r={1.5} fill={NARANJA} stroke={NARANJA} />
        </>
      ) : i === 1 ? (
        <>
          <path d="M4 18h34v26H4zM38 26h12l10 10v8H38z" {...p} />
          <circle cx={16} cy={48} r={5} {...p} />
          <circle cx={48} cy={48} r={5} {...p} />
        </>
      ) : (
        <>
          <path d="M6 10h34v22H20l-8 8v-8H6z" {...p} />
          <path d="M26 40h14l8 8v-8h6V24H46" {...p} />
        </>
      )}
    </svg>
  );
};

export const Tarjetas: React.FC<{ readonly t: number; readonly fps: number; readonly pasos: readonly string[] }> = ({
  t,
  fps,
  pasos,
}) => {
  const salida = 1 - seg(t, 20.0, 20.5);
  if (salida <= 0) return null;
  const inicios = [16.0, 17.6, 19.1];
  return (
    <div style={{ position: "absolute", right: 100, top: 200, width: 640, display: "flex", flexDirection: "column", gap: 26, opacity: salida }}>
      {pasos.slice(0, 3).map((texto, i) => {
        const k = spring({ frame: Math.round((t - inicios[i]) * fps), fps, config: { damping: 14, stiffness: 150 } });
        if (t < inicios[i]) return null;
        return (
          <div
            key={texto}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 26,
              padding: "24px 30px",
              borderRadius: 22,
              background: "rgba(11,20,40,0.86)",
              borderLeft: `8px solid ${NARANJA}`,
              boxShadow: "0 20px 50px rgba(0,0,0,0.45)",
              transform: `translateX(${(1 - k) * 160}px)`,
              opacity: Math.min(1, k * 1.6),
            }}
          >
            <Icono i={i} />
            <span style={{ fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 44, color: CREMA, lineHeight: 1.1 }}>{texto}</span>
          </div>
        );
      })}
    </div>
  );
};

// ---------- Frase final
export const FraseFinal: React.FC<{ readonly t: number; readonly titulo: string }> = ({ t, titulo }) => {
  const a = seg(t, 20.3, 21.0, Easing.out(Easing.cubic));
  if (a <= 0) return null;
  return (
    <>
      <div style={{ position: "absolute", inset: 0, background: `rgba(11,20,40,${0.72 * a})` }} />
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "0 160px",
          textAlign: "center",
          opacity: a,
          transform: `translateY(${(1 - a) * 40}px)`,
        }}
      >
        <h1
          style={{
            fontFamily: FUENTE_TITULO,
            fontWeight: 700,
            fontSize: 150,
            lineHeight: 1.02,
            letterSpacing: "-0.02em",
            color: CREMA,
            margin: 0,
            textWrap: "balance",
            textShadow: "0 12px 50px rgba(0,0,0,0.6)",
          }}
        >
          {titulo}
        </h1>
      </div>
    </>
  );
};

void COLOR;
void CAMION_X;
void CAMION_Z;
