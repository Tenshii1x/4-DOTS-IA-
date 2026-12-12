import { ThreeCanvas } from "@remotion/three";
import React, { useLayoutEffect } from "react";
import { useThree } from "@react-three/fiber";
import { AbsoluteFill, Easing } from "remotion";
import { Luces } from "../../three/Piezas";
import { Sombra } from "../../three/escena_problema/Personajes";
import { CASO } from "../../contenido/casoSolucion";
import { SOLUCION as S } from "../../contenido/sincronia";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { MEDIDA, Mueble, Tipo } from "./Muebles";
import { ip } from "./util";

type V3 = [number, number, number];

// Interior del furgón (m): largo en x, ancho en z, alto en y. Origen = centro del piso.
export const INT = { largo: 3.05, ancho: 1.9, alto: 1.85 };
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

const FILAS_X = [-1.35, -.79, -.23];

export const ITEMS: Item[] = [
  pon("sofa", -1.39, -.90, 0, 0),
  pon("lampara", 1.01, -.65, 0, 1),
  ...FILAS_X.map((x, i) => pon("caja", x, .34, 0, 2 + i)),
  ...FILAS_X.map((x, i) => pon("caja", x, .34, MEDIDA.caja[1], 5 + i)),
];

// Verifica los límites del furgón y las intersecciones entre piezas.
const cruza = (a: Item, b: Item) =>
  Math.abs(a.x - b.x) < (a.size[0] + b.size[0]) / 2 - 1e-6 &&
  Math.abs(a.z - b.z) < (a.size[2] + b.size[2]) / 2 - 1e-6 &&
  a.y < b.y + b.size[1] - 1e-6 &&
  b.y < a.y + a.size[1] - 1e-6;
if (ITEMS.length !== CASO.piezas) throw new Error("El plan no coincide con el inventario confirmado");
ITEMS.forEach((a, i) => {
  if (a.x - a.size[0] / 2 < X0 - 1e-6 || a.x + a.size[0] / 2 > X1 + 1e-6 || a.z - a.size[2] / 2 < Z0 - 1e-6 || a.z + a.size[2] / 2 > Z1 + 1e-6 || a.y + a.size[1] > INT.alto) {
    throw new Error(`Pieza ${i} (${a.tipo}) fuera del furgón`);
  }
  ITEMS.slice(i + 1).forEach((b, j) => {
    if (cruza(a, b)) throw new Error(`Piezas ${i} (${a.tipo}) y ${i + 1 + j} (${b.tipo}) se cruzan`);
  });
});

const ACOMODO = .28;
const PASO = (S.cargaLista - S.armado - ACOMODO) / (ITEMS.length - 1);
const inicioPieza = (it: Item) => S.armado + it.t * PASO;

const Rueda: React.FC<{ readonly p: V3 }> = ({ p }) => (
  <group position={p}>
    <Sombra x={0} y={-.398} z={0} ancho={.39} fondo={.18} opacidad={.65} />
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

// El marco del corte coincide con la altura interior del furgón.
const ALTO_V = INT.alto;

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
    {/* chasis y cabina */}
    <Bloque s={[INT.largo + 1.5, 0.22, 1.5]} p={[0.55, -0.25, 0]} c="#26324D" />
    <Bloque s={[1.25, 1.5, 2.0]} p={[X1 + 0.8, 0.75 - 0.14, 0]} c={COLOR.naranja} />
    <Bloque s={[0.5, 0.62, 1.85]} p={[X1 + 1.25, 1.1, 0]} c="#2B3E66" />
    <Bloque s={[0.6, 0.5, 0.04]} p={[X1 + 0.75, 1.0, Z1 + 0.0]} c="#9DB7FF" />
    <Bloque s={[0.08, 0.22, 1.5]} p={[X1 + 1.45, 0.05, 0]} c="#FFD9A8" />
    <Rueda p={[-.91, -0.5, 1.0]} />
    <Rueda p={[-.91, -0.5, -1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, 1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, -1.0]} />
    {/* suelo */}
    <mesh position={[0.5, -.95, 0]}>
      <cylinderGeometry args={[4.6, 4.6, 0.1, 64]} />
      <meshStandardMaterial color="#1B2D52" flatShading roughness={1} />
    </mesh>
  </group>
);

const Pieza: React.FC<{ readonly it: Item; readonly s: number }> = ({ it, s }) => {
  const inicio = inicioPieza(it);
  if (s < inicio) return null;
  const progreso = Easing.out(Easing.cubic)(ip(s, [inicio, inicio + ACOMODO], [0, 1]));
  return (
    <>
      {progreso < 1 && <mesh position={[it.x, it.y + .005, it.z]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[it.size[0], it.size[2]]} />
        <meshBasicMaterial color="#2EE6A6" transparent opacity={.65} depthWrite={false} />
      </mesh>}
      {it.y === 0 && <Sombra x={it.x} y={.003} z={it.z} ancho={it.size[0] * .53} fondo={it.size[2] * .54} opacidad={.63 * progreso} />}
      <group position={[it.x, it.y + (1 - progreso) * 1.1, it.z]} rotation={[0, it.giro ? -Math.PI / 2 : 0, 0]}>
        <Mueble tipo={it.tipo} />
      </group>
    </>
  );
};

export const Camion3D: React.FC<{ readonly segundo: number; readonly titulo: number }> = ({ segundo: s, titulo }) => {
  const orbita = ip(s, [S.armado, S.unViaje], [0, 1]);
  const camX = -4.27 + orbita * .95;
  const camZ = 8.65 - orbita * .28;
  const asentadas = s >= S.cargaLista ? ITEMS.length : ITEMS.filter((it) => s >= inicioPieza(it) + ACOMODO).length;
  const entrada = ip(s, [S.armado, S.armado + .29], [0, 1]);
  const viaje = s >= S.unViaje;

  return (
    <AbsoluteFill style={{ opacity: entrada, fontFamily: FUENTE_TEXTO }}>
      <div style={{ position: "absolute", left: 655, top: 103, transform: `translateX(${44 * (1 - entrada)}px)` }}>
      <ThreeCanvas width={1180} height={835} camera={{ position: [camX, 4.4, camZ], fov: 37, near: .1, far: 80 }}>
        <Luces />
        <CamLook x={camX} z={camZ} />
        <CamionCorte />
        {ITEMS.map((it, i) => <Pieza key={i} it={it} s={s} />)}
      </ThreeCanvas>
      </div>
      <div style={{ position: "absolute", left: 123, top: 315, width: 555, opacity: titulo }}>
        <div style={{ color: COLOR.naranja, fontSize: 28, fontWeight: 800 }}>Plan de carga</div>
        <div style={{ fontFamily: FUENTE_TITULO, fontSize: 90, fontWeight: 750, lineHeight: 1.02, marginTop: 19, color: COLOR.crema }}>
          {viaje ? "1 solo viaje" : "Cada pieza en su lugar"}
        </div>
        <div style={{ color: COLOR.crema, fontSize: 32, marginTop: 24 }}>Camioneta de caja 10 pies</div>
      </div>
      <div style={{ position: "absolute", left: 910, bottom: 100, width: 660, color: COLOR.crema }}>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 28, fontWeight: 750 }}>
          <span>Plan de carga · Piezas acomodadas</span>
          <span style={{ color: "#57EBC0", fontVariantNumeric: "tabular-nums" }}>{asentadas} / {ITEMS.length}</span>
        </div>
        <div style={{ marginTop: 15, height: 7, background: "#495772", borderRadius: 5 }}>
          <div style={{ width: `${100 * asentadas / ITEMS.length}%`, background: "#2EE6A6", height: 7, borderRadius: 5 }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};

const CamLook: React.FC<{ readonly x: number; readonly z: number }> = ({ x, z }) => {
  const camera = useThree((state) => state.camera);
  useLayoutEffect(() => {
    camera.position.set(x, 4.4, z);
    camera.lookAt(.45, .65, 0);
    camera.updateMatrixWorld();
  }, [camera, x, z]);
  return null;
};

