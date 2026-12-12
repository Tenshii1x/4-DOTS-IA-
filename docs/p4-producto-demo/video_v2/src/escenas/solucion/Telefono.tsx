import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import React, { useLayoutEffect } from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { PerspectiveCamera, Vector3 } from "three";
import { CASO } from "../../contenido/casoSolucion";
import { SOLUCION as S } from "../../contenido/sincronia";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { CAJAS_FOTO, LAMPARA_FOTO, Sala, SOFA_SALA } from "../../three/escena_problema/Sala";
import { ip, pulso } from "./util";

const W = 554;
const H = 903;
const FOTO_W = 504;
const FOTO_H = 345;
const CAMARA = { position: [-.48, 1.56, 4.55] as [number, number, number], fov: 31 };
const FOCO = new Vector3(-.48, .78, -1.55);

const UI = { azul: "#0C3156", accion: "#0C5DA8", fondo: "#F2F6FA", borde: "#D5E1EE", suave: "#48617E", verde: "#137958", naranja: "#FF8616" };
const tarjeta = { background: "white", border: `1px solid ${UI.borde}`, borderRadius: 20, padding: 19 };
const tituloApp = { fontSize: 39, fontWeight: 800, lineHeight: 1.08, letterSpacing: "-.035em", margin: 0 };

const Encuadre: React.FC = () => {
  const camera = useThree((state) => state.camera);
  useLayoutEffect(() => {
    camera.lookAt(FOCO);
    camera.updateMatrixWorld();
  }, [camera]);
  return null;
};

const proyeccion = new PerspectiveCamera(CAMARA.fov, FOTO_W / FOTO_H, .1, 80);
proyeccion.position.set(...CAMARA.position);
proyeccion.lookAt(FOCO);
proyeccion.updateMatrixWorld();

const recuadro = ([x, y, z]: readonly number[], [w, h, d]: readonly number[]) => {
  const puntos = [-1, 1].flatMap((a) => [0, 1].flatMap((b) => [-1, 1].map((c) => (
    new Vector3(x + a * w / 2, y + b * h, z + c * d / 2).project(proyeccion)
  ))));
  const xs = puntos.map((pt) => (pt.x + 1) * FOTO_W / 2);
  const ys = puntos.map((pt) => (1 - pt.y) * FOTO_H / 2);
  const left = Math.min(...xs);
  const top = Math.min(...ys);
  return { left, top, width: Math.max(...xs) - left, height: Math.max(...ys) - top };
};

const detecciones = [
  { etiqueta: "Sofá", rect: recuadro(SOFA_SALA, [2.29, 1.03, .98]), offset: 0 },
  { etiqueta: "Lámpara", rect: recuadro(LAMPARA_FOTO, [.40, 1.60, .40]), offset: .26 },
  ...CAJAS_FOTO.map((caja, i) => ({ rect: recuadro(caja, [.50, .411, .40]), offset: .52 + i * .105, etiqueta: "" })),
];

const Pasos: React.FC<{ activo: number }> = ({ activo }) => (
  <div style={{ display: "flex", padding: "18px 0", position: "relative" }}>
    <div style={{ position: "absolute", left: "12.5%", right: "12.5%", height: 2, background: UI.borde, top: 35 }} />
    {["Solicitud", "Evidencia", "Análisis IA", "Cotización"].map((paso, i) => (
      <div key={paso} style={{ flex: 1, position: "relative", display: "grid", justifyItems: "center", gap: 5, color: i <= activo ? UI.azul : UI.suave, fontSize: 17, fontWeight: 750 }}>
        <span style={{
          width: 34, height: 34, borderRadius: "50%", display: "grid", placeItems: "center",
          background: i < activo ? UI.verde : i === activo ? UI.accion : UI.fondo,
          color: i <= activo ? "white" : UI.suave, boxShadow: `0 0 0 2px ${UI.borde}`,
        }}>{i < activo ? "✓" : i + 1}</span>
        {paso}
      </div>
    ))}
  </div>
);

const Evidencia: React.FC<{ t: number }> = ({ t }) => {
  const capturada = t >= S.fotografia;
  const detectada = t >= S.reconoce + 1.05;
  const flash = capturada ? ip(t, [S.fotografia, S.fotografia + .24], [.8, 0]) : 0;
  return (
    <>
      <div style={{ width: FOTO_W, height: FOTO_H, position: "relative", overflow: "hidden", borderRadius: 15, boxShadow: `0 0 0 1px ${UI.borde}` }}>
        <ThreeCanvas width={FOTO_W} height={FOTO_H} camera={CAMARA}>
          <Encuadre />
          <color attach="background" args={["#D3B9A3"]} />
          <ambientLight color="#FFF0DF" intensity={1.03} />
          <directionalLight color="#FFF4DF" position={[5, 7, 5]} intensity={2.12} />
          <directionalLight color="#FFE3C9" position={[-4, 3, 3]} intensity={.78} />
          <Sala despues={false} foto />
        </ThreeCanvas>
        <div style={{ position: "absolute", inset: 0, background: "white", opacity: flash }} />
        {detecciones.map(({ etiqueta, rect, offset }, i) => t >= S.reconoce + offset && (
          <div key={i} style={{ position: "absolute", ...rect, border: "2px solid #56F4CD", borderRadius: 5, boxSizing: "border-box", boxShadow: "0 0 0 1px #0B4C4A" }}>
            {etiqueta && <span style={{ position: "absolute", bottom: "100%", left: 0, background: "#07604E", color: "white", padding: "3px 7px", fontSize: 19, fontWeight: 750, borderRadius: "5px 5px 0 0" }}>{etiqueta}</span>}
          </div>
        ))}
        {detectada && <span style={{
          position: "absolute", right: 26, bottom: 14, padding: "5px 10px",
          borderRadius: 8, background: "#07604E", color: "white", fontSize: 22, fontWeight: 750,
        }}>6 cajas</span>}
      </div>
      <div style={{ ...tarjeta, marginTop: 18, fontSize: 26, fontWeight: 750, color: capturada ? UI.verde : UI.accion }}>
        {detectada ? "✓ Sofá, lámpara y 6 cajas" : capturada ? "✓ Foto de la sala añadida" : "◉ Tomar foto"}
      </div>
    </>
  );
};

const Conversacion: React.FC<{ t: number }> = ({ t }) => (
  <div style={{ ...tarjeta, display: "grid", gap: 14 }}>
    <div style={{ color: UI.suave, fontSize: 22, fontWeight: 750 }}>6 cajas cerradas</div>
    <div style={{ background: "#EBF3FC", borderRadius: 14, padding: "16px 19px" }}>
      <div style={{ color: UI.accion, fontSize: 20, fontWeight: 800 }}>Agente</div>
      <div style={{ fontSize: 37, fontWeight: 750, lineHeight: 1.15 }}>¿Qué contienen estas cajas?</div>
    </div>
    {t >= S.respuesta && <div style={{ marginLeft: 32, background: "#E5F4EB", borderRadius: 14, padding: "14px 18px" }}>
      <div style={{ color: UI.verde, fontSize: 20, fontWeight: 800 }}>Lucía</div>
      <div style={{ fontSize: 29, fontWeight: 700 }}>{CASO.respuesta}</div>
    </div>}
  </div>
);

const Dato: React.FC<{ etiqueta: string; valor: string; fondo: string }> = ({ etiqueta, valor, fondo }) => (
  <div style={{ background: fondo, borderRadius: 12, padding: "11px 14px" }}>
    <div style={{ color: UI.suave, fontSize: 19, fontWeight: 650 }}>{etiqueta}</div>
    <div style={{ fontSize: 30, fontWeight: 800, fontVariantNumeric: "tabular-nums", marginTop: 3 }}>{valor}</div>
  </div>
);

const Cotizacion: React.FC<{ t: number }> = ({ t }) => {
  const pdf = t >= S.pdfListo;
  const pedido = t >= S.pedidoListo;
  const toque = pdf ? S.pedido : S.pdf;
  const presion = pulso(t, toque - .03, toque + .35);
  return (
    <div style={{ ...tarjeta, display: "grid", gap: 11, boxShadow: "0 8px 28px #12375B12" }}>
      <div style={{ fontSize: 24, fontWeight: 800, color: UI.verde }}>✓ Inventario confirmado</div>
      <div style={{ fontSize: 22, color: UI.suave, lineHeight: 1.38 }}>
        <div style={{ display: "flex", justifyContent: "space-between" }}><span>Sofá y lámpara de pie</span><strong>1 de cada uno</strong></div>
        <div style={{ borderTop: "1px solid #E5EBF1", marginTop: 6, paddingTop: 6 }}><strong>{CASO.cajas} cajas</strong> · {CASO.respuesta}</div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        <Dato etiqueta="Volumen estimado" valor={`${CASO.m3} m³`} fondo="#EAF2FC" />
        <Dato etiqueta="Peso estimado" valor={`${CASO.kg} kg`} fondo="#F3EEFB" />
      </div>
      {t >= S.recomienda && <>
        <div style={{ border: "1px solid #F3C485", background: "#FFF6E8", borderRadius: 12, padding: "11px 14px" }}>
          <div style={{ fontSize: 19, color: UI.suave }}>Vehículo recomendado</div>
          <div style={{ fontSize: 27, fontWeight: 800 }}>Camioneta de caja de 10 pies</div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1.3fr", gap: 10 }}>
          <Dato etiqueta="Personal" valor="1 ayudante" fondo="#EAF5ED" />
          {t >= S.precio && <Dato etiqueta="Precio de ejemplo" valor="$250–$330" fondo="#EAF5ED" />}
        </div>
      </>}
      {t >= S.revisa && <div style={{ display: "grid", gap: 8 }}>
        <div style={{
          textAlign: "center", border: `1px solid ${UI.borde}`, borderRadius: 11, padding: 11,
          color: pdf ? UI.verde : UI.accion, fontSize: 24, fontWeight: 800,
          transform: `scale(${pdf ? 1 : 1 - .045 * presion})`, background: pdf ? "#E6F4ED" : "#EBF3FC",
        }}>{pdf ? "✓ PDF de cotización listo" : "Descargar PDF"}</div>
        {pdf && <div style={{
          textAlign: "center", borderRadius: 11, padding: 11, fontSize: 24, fontWeight: 800,
          background: pedido ? "#DCFAE9" : "linear-gradient(100deg,#FF9D34,#FF8010)",
          color: pedido ? UI.verde : "#382000", transform: `scale(${1 - .045 * presion})`,
        }}>{pedido ? "✓ Camión pedido" : "Solicitar servicio →"}</div>}
      </div>}
    </div>
  );
};

export const Telefono: React.FC<{ segundo: number; traslado: number; salida: number }> = ({ segundo: t, traslado, salida }) => {
  const etapa = t >= S.calcula ? 3 : t >= S.reconoce ? 2 : 1;
  const titulo = t >= S.pedido ? "Pide el camión"
    : t >= S.pdf ? "Genera el PDF"
    : t >= S.revisa ? "Revisa tu cotización"
    : t >= S.precio ? "Precio estimado"
    : t >= S.recomienda ? "Vehículo y ayuda"
    : t >= S.calcula ? "Volumen y peso"
    : t >= S.pregunta ? "¿Qué hay en las cajas?"
    : t >= S.reconoce ? "El agente identifica los objetos"
    : "Fotografía tu mudanza";
  const resumen = t >= S.pdf ? "Cotización lista para compartir"
    : t >= S.revisa ? "Confirma los datos antes de pedir"
    : t >= S.precio ? "US$ 250–330"
    : t >= S.recomienda ? "Camioneta de 10 pies y 1 ayudante"
    : t >= S.calcula ? `${CASO.m3} m³ · ${CASO.kg} kg`
    : t >= S.pregunta ? "El agente consulta a Lucía"
    : t >= S.reconoce + 1.05 ? "1 sofá, 1 lámpara y 6 cajas" : "";
  const tituloPantalla = etapa === 3 ? "Cotización final" : etapa === 2 ? "Análisis con IA" : "Captura de evidencia";

  return (
    <AbsoluteFill style={{ fontFamily: FUENTE_TEXTO, opacity: 1 - salida }}>
      <div style={{ position: "absolute", left: 120, top: 304, width: 850, opacity: ip(t, [S.armado - .28, S.armado - .10], [1, 0]) }}>
        <div style={{ display: "flex", alignItems: "center", gap: 17, color: COLOR.naranja, fontSize: 30, fontWeight: 700 }}>
          <Img src={staticFile("marca/cotiza_carga_icono.svg")} style={{ width: 54, height: 54, borderRadius: 13 }} />
          Cotiza Carga
        </div>
        <div style={{ marginTop: 25, color: COLOR.crema, fontFamily: FUENTE_TITULO, fontSize: 94, fontWeight: 700, lineHeight: 1.02, letterSpacing: "-.04em" }}>{titulo}</div>
        {resumen && <div style={{ marginTop: 32, fontSize: t >= S.calcula && t < S.recomienda || t >= S.precio && t < S.revisa ? 72 : 46, lineHeight: 1.17, fontWeight: 700, color: "#77E4C7", fontVariantNumeric: "tabular-nums" }}>{resumen}</div>}
        {t >= S.precio && t < S.revisa && <div style={{ color: COLOR.crema, fontSize: 34, marginTop: 14 }}>Tarifas de ejemplo</div>}
      </div>
      <div style={{
        position: "absolute", left: 1108 - traslado * 977, top: 72 + traslado * 76, padding: 12,
        borderRadius: 58, background: "#091625", border: "2px solid #63768C",
        transformOrigin: "top left", transform: `scale(${1 - traslado * .20})`,
        boxShadow: "0 30px 85px #050B17AA",
      }}>
        <div style={{ width: W, height: H, borderRadius: 44, overflow: "hidden", background: UI.fondo, color: UI.azul }}>
          <div style={{ height: 70, display: "flex", alignItems: "center", gap: 12, padding: "0 26px", background: UI.azul, color: "white", fontSize: 28, fontWeight: 800 }}>
            <Img src={staticFile("marca/cotiza_carga_icono.svg")} style={{ width: 37, height: 37, borderRadius: 10 }} />
            <span>Cotiza <span style={{ color: UI.naranja }}>Carga</span></span>
          </div>
          <div style={{ padding: "25px 25px 0" }}>
            <h2 style={tituloApp}>{tituloPantalla}</h2>
            <Pasos activo={etapa} />
            {t < S.pregunta ? <Evidencia t={t} /> : t < S.calcula ? <Conversacion t={t} /> : <Cotizacion t={t} />}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
