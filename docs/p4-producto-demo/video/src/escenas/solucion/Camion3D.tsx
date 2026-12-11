import { ThreeCanvas } from "@remotion/three";
import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Luces } from "../../three/Piezas";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { MEDIDA, Mueble, Tipo } from "./Muebles";
import { ip } from "./util";

type V3 = [number, number, number];

// Interior del furgón (m): largo en x, ancho en z, alto en y. Origen = centro del piso.
export const INT = { largo: 4.3, ancho: 2.2, alto: 2.2 };
const X0 = -INT.largo / 2;
const X1 = INT.largo / 2;
const Z0 = -INT.ancho / 2;
const Z1 = INT.ancho / 2;

// giro: 0 = el frente mira a +z (hacia la cámara); 1 = girado 90° (el ancho del modelo queda a lo largo de z).
type Item = { tipo: Tipo; giro: 0 | 1; size: V3; x: number; y: number; z: number; t: number };

// Se define por la esquina (x0, z0) y la base y; el tamaño sale de MEDIDA. Así no se cruzan (verificado abajo).
const pon = (tipo: Tipo, x0: number, z0: number, y: number, t: number, giro: 0 | 1 = 0): Item => {
  const [w, h, d] = MEDIDA[tipo];
  const size: V3 = giro ? [d, h, w] : [w, h, d];
  return { tipo, giro, size, x: x0 + size[0] / 2, z: z0 + size[2] / 2, y, t };
};

const FILAS_X = [-2.15, -1.6]; // dos filas de cajas grandes (0.55 de fondo cada una)
const COLS_Z = [-1.08, -0.38, 0.32]; // 3 de 0.7 de ancho
const COLS_M = [-1.08, -0.56, -0.04, 0.48]; // 4 cajas medianas de 0.5

export const ITEMS: Item[] = [
  // Frente del furgón
  pon("ropero", X1 - 0.68, Z0 + 0.02, 0, 0, 1),
  pon("refri", X1 - 0.7, 0.32, 0, 1, 1),
  // Sofá a lo largo de la pared del fondo
  pon("sofa", -0.9, Z0, 0, 2),
  pon("tele", 0.2, 0.71, 0, 3),
  pon("escritorio", 0.05, 0.0, 0, 4),
  pon("silla", -0.7, 0.0, 0, 5),
  // cajas sobre el sofá
  pon("cajaGrande", -0.55, -0.95, 0.83, 6, 1),
  pon("caja", 0.1, -0.9, 0.83, 7, 1),
  // Fondo: cajas apiladas en 3 niveles
  ...FILAS_X.flatMap((x, i) => COLS_Z.map((z, j) => pon("cajaGrande", x, z, 0, 8 + i * 3 + j, 1))),
  ...FILAS_X.flatMap((x, i) => COLS_Z.map((z, j) => pon("cajaGrande", x, z, 0.55, 14 + i * 3 + j, 1))),
  ...FILAS_X.flatMap((x, i) => COLS_M.map((z, j) => pon("caja", x + 0.075, z, 1.1, 20 + i * 4 + j, 1))),
];

// Verificación en tiempo de carga: ninguna pieza se cruza con otra ni sale del furgón.
const cruza = (a: Item, b: Item) =>
  Math.abs(a.x - b.x) < (a.size[0] + b.size[0]) / 2 - 1e-6 &&
  Math.abs(a.z - b.z) < (a.size[2] + b.size[2]) / 2 - 1e-6 &&
  a.y < b.y + b.size[1] - 1e-6 &&
  b.y < a.y + a.size[1] - 1e-6;
ITEMS.forEach((a, i) => {
  if (a.x - a.size[0] / 2 < X0 - 1e-6 || a.x + a.size[0] / 2 > X1 + 1e-6 || a.z - a.size[2] / 2 < Z0 - 1e-6 || a.z + a.size[2] / 2 > Z1 + 1e-6 || a.y + a.size[1] > INT.alto) {
    throw new Error(`Pieza ${i} (${a.tipo}) fuera del furgón`);
  }
  ITEMS.slice(i + 1).forEach((b, j) => {
    if (cruza(a, b)) throw new Error(`Piezas ${i} (${a.tipo}) y ${i + 1 + j} (${b.tipo}) se cruzan`);
  });
});

const T0 = 12.6; // s en que entra el primero (tiempo de escena)
const PASO = 0.15;
const VUELO = 0.85;

const Rueda: React.FC<{ readonly p: V3 }> = ({ p }) => (
  <group position={p}>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.4, 0.4, 0.3, 14]} />
      <meshStandardMaterial color="#0B1222" flatShading roughness={0.9} />
    </mesh>
    <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, p[2] > 0 ? 0.04 : -0.04]}>
      <cylinderGeometry args={[0.2, 0.2, 0.3, 10]} />
      <meshStandardMaterial color="#A9B1C3" flatShading />
    </mesh>
  </group>
);

const Bloque: React.FC<{ readonly s: V3; readonly p: V3; readonly c: string }> = ({ s, p, c }) => (
  <mesh position={p}>
    <boxGeometry args={s} />
    <meshStandardMaterial color={c} flatShading roughness={0.85} />
  </mesh>
);

// Altura dibujada de las paredes: un poco mayor que el interior para que nada sobresalga.
const ALTO_V = 2.8;

// Camión en corte: sin pared del lado de la cámara ni techo, para ver cómo se acomoda la carga.
const CamionCorte: React.FC = () => (
  <group>
    <Bloque s={[INT.largo + 0.16, 0.14, INT.ancho + 0.16]} p={[0, -0.07, 0]} c="#E6E0D2" />
    <Bloque s={[INT.largo + 0.16, 0.05, 0.05]} p={[0, -0.02, Z1 + 0.08]} c={COLOR.naranja} />
    {/* pared del fondo (lado -z) y pared del frente (+x) */}
    <Bloque s={[INT.largo + 0.16, ALTO_V, 0.08]} p={[0, ALTO_V / 2, Z0 - 0.04]} c="#F4F1EA" />
    <Bloque s={[0.08, ALTO_V, INT.ancho]} p={[X1 + 0.04, ALTO_V / 2, 0]} c="#D9D1BF" />
    {/* líneas de piso en la pared del fondo (marco naranja) */}
    <Bloque s={[INT.largo + 0.16, 0.06, 0.1]} p={[0, ALTO_V, Z0 - 0.04]} c={COLOR.naranja} />
    <Bloque s={[0.06, 0.06, INT.ancho]} p={[X1 + 0.04, ALTO_V, 0]} c={COLOR.naranja} />
    <Bloque s={[0.07, ALTO_V, 0.07]} p={[X0 - 0.03, ALTO_V / 2, Z1 + 0.02]} c={COLOR.naranja} />
    <Bloque s={[0.07, ALTO_V, 0.07]} p={[X0 - 0.03, ALTO_V / 2, Z0 - 0.02]} c={COLOR.naranja} />
    <Bloque s={[INT.largo + 0.16, 0.06, 0.06]} p={[0, ALTO_V, Z1 + 0.02]} c={COLOR.naranja} />
    <Bloque s={[0.06, 0.06, INT.ancho]} p={[X0 - 0.03, ALTO_V, 0]} c={COLOR.naranja} />
    {/* chasis y cabina */}
    <Bloque s={[INT.largo + 1.5, 0.22, 1.5]} p={[0.55, -0.25, 0]} c="#26324D" />
    <Bloque s={[1.25, 1.5, 2.0]} p={[X1 + 0.8, 0.75 - 0.14, 0]} c={COLOR.naranja} />
    <Bloque s={[0.5, 0.62, 1.85]} p={[X1 + 1.25, 1.1, 0]} c="#2B3E66" />
    <Bloque s={[0.6, 0.5, 0.04]} p={[X1 + 0.75, 1.0, Z1 + 0.0]} c="#9DB7FF" />
    <Bloque s={[0.08, 0.22, 1.5]} p={[X1 + 1.45, 0.05, 0]} c="#FFD9A8" />
    <Rueda p={[-1.45, -0.5, 1.0]} />
    <Rueda p={[-1.45, -0.5, -1.0]} />
    <Rueda p={[-0.45, -0.5, 1.0]} />
    <Rueda p={[-0.45, -0.5, -1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, 1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, -1.0]} />
    {/* suelo */}
    <mesh position={[0.5, -0.9, 0]}>
      <cylinderGeometry args={[4.6, 4.6, 0.1, 64]} />
      <meshStandardMaterial color="#1B2D52" flatShading roughness={1} />
    </mesh>
  </group>
);

const Pieza: React.FC<{ readonly it: Item; readonly s: number }> = ({ it, s }) => {
  const ini = T0 + it.t * PASO;
  const t = ip(s, [ini, ini + VUELO], [0, 1], (u) => u * u * (3 - 2 * u));
  if (s < ini) return null;
  const desde: V3 = [X0 - 3.6, 3.2 + (it.t % 3) * 0.4, it.z * 1.6 + 2.4];
  const arco = Math.sin(t * Math.PI) * 1.1;
  const pos: V3 = [
    desde[0] + (it.x - desde[0]) * t,
    desde[1] + (it.y - desde[1]) * t + arco,
    desde[2] + (it.z - desde[2]) * t,
  ];
  const giro = (1 - t) * (it.t % 2 === 0 ? 1.6 : -1.6);
  const asienta = Math.max(0, 1 - Math.abs((s - (ini + VUELO)) / 0.18)) * (s >= ini + VUELO - 0.02 ? 1 : 0);
  return (
    <group position={pos} rotation={[(1 - t) * 0.5, giro, (1 - t) * 0.3]} scale={[1 + asienta * 0.05, 1 - asienta * 0.07, 1 + asienta * 0.05]}>
      <group rotation={[0, it.giro ? -Math.PI / 2 : 0, 0]}>
        <Mueble tipo={it.tipo} />
      </group>
    </group>
  );
};

export const Camion3D: React.FC<{ readonly local: number }> = ({ local }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const s = local; // segundos de escena
  const orbita = ip(s, [12, 20], [0, 1], (u) => u);
  const camX = -4.6 + orbita * 1.2;
  const camZ = 10.4 - orbita * 0.4;
  const aparece = ip(s, [11.6, 12.4], [0, 1]);

  // Fracción de piezas ya asentadas → % de espacio aprovechado (se muestra hasta ~90 %).
  const asentadas = ITEMS.reduce((n, it) => {
    const fin = T0 + it.t * PASO + VUELO;
    return n + ip(s, [fin - 0.2, fin], [0, 1]);
  }, 0);
  const frac = asentadas / ITEMS.length;
  const pct = Math.round(90 * Math.pow(frac, 0.85));

  const ultima = T0 + Math.max(...ITEMS.map((i) => i.t)) * PASO + VUELO;
  const sello = spring({ frame: Math.max(0, Math.round((s - (ultima + 0.3)) * fps)), fps, config: { damping: 11, mass: 0.8 } });
  const selloVisible = s >= ultima + 0.3;

  return (
    <AbsoluteFill style={{ opacity: aparece }}>
      <ThreeCanvas
        width={width}
        height={height}
        camera={{ position: [camX, 4.6, camZ], fov: 34, near: 0.1, far: 80 }}
        onCreated={({ camera }) => {
          camera.lookAt(0.9, 0.5, 0);
        }}
      >
        <Luces />
        <CamLook x={camX} z={camZ} />
        <CamionCorte />
        {ITEMS.map((it, i) => (
          <Pieza key={i} it={it} s={s} />
        ))}
      </ThreeCanvas>
      {/* barra de espacio aprovechado */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 70, display: "flex", justifyContent: "center", opacity: ip(s, [12.3, 12.9], [0, 1]) }}>
        <div style={{ width: 880, padding: "20px 30px 24px", borderRadius: 30, background: "rgba(12,21,40,0.78)", border: "1px solid rgba(255,255,255,0.12)", fontFamily: FUENTE_TEXTO }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", color: COLOR.crema }}>
            <span style={{ fontWeight: 600, fontSize: 28, opacity: 0.9 }}>Espacio aprovechado</span>
            <span style={{ fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 56, color: "#2EE6A6" }}>{pct}%</span>
          </div>
          <div style={{ marginTop: 10, height: 20, borderRadius: 10, background: "rgba(255,255,255,0.14)", overflow: "hidden" }}>
            <div style={{ width: `${pct}%`, height: "100%", borderRadius: 10, background: "linear-gradient(90deg, #FF9B5C, #2EE6A6)" }} />
          </div>
        </div>
      </div>
      {/* sello */}
      {selloVisible ? (
        <div
          style={{
            position: "absolute",
            left: 130,
            top: 120,
            padding: "22px 44px",
            borderRadius: 24,
            border: "7px solid #2EE6A6",
            color: "#2EE6A6",
            background: "rgba(12,21,40,0.82)",
            fontFamily: FUENTE_TITULO,
            fontWeight: 700,
            fontSize: 78,
            letterSpacing: "0.02em",
            textTransform: "uppercase",
            opacity: Math.min(1, sello * 1.4),
            transform: `rotate(-7deg) scale(${interpolate(sello, [0, 1], [2.2, 1])})`,
          }}
        >
          1 solo viaje
        </div>
      ) : null}
      <span style={{ display: "none" }}>{frame}</span>
    </AbsoluteFill>
  );
};

// Mira siempre al centro del camión aunque la cámara orbite.
const CamLook: React.FC<{ readonly x: number; readonly z: number }> = ({ x, z }) => {
  const { camera } = useThreeCamera();
  camera.position.set(x, 4.6, z);
  camera.lookAt(0.9, 0.35, 0);
  camera.updateProjectionMatrix();
  return null;
};
import { useThree } from "@react-three/fiber";
const useThreeCamera = () => useThree();
