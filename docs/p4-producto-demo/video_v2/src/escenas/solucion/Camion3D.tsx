import { ThreeCanvas } from "@remotion/three";
import React, { useLayoutEffect } from "react";
import { useThree } from "@react-three/fiber";
import { AbsoluteFill, Easing } from "remotion";
import { Furgon } from "./Furgon";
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
type Item = {
  tipo: Tipo;
  giro: 0 | 1;
  size: V3;
  x: number;
  y: number;
  z: number;
  t: number;
};

// Se define por la esquina (x0, z0) y la base y; el tamaño sale de MEDIDA. Así no se cruzan (verificado abajo).
const pon = (
  tipo: Tipo,
  x0: number,
  z0: number,
  y: number,
  t: number,
  giro: 0 | 1 = 0,
): Item => {
  const [w, h, d] = MEDIDA[tipo];
  const size: V3 = giro ? [d, h, w] : [w, h, d];
  return { tipo, giro, size, x: x0 + size[0] / 2, z: z0 + size[2] / 2, y, t };
};

// El sofá deja un hueco a la izquierda para el pie de la lámpara.
// Seis cajas giradas ocupan 2,83 m longitudinales. Libros y utensilios primero.
export const ITEMS: Item[] = [
  pon("sofa", -0.9, -0.91, 0, 0),
  pon("lampara", -1.42, -0.7, 0, 1),
  ...["libros", "libros", "utensilios", "ropa", "ropa", "varios"].map((_, i) =>
    pon("caja", 0.99 - i * 0.48, 0.258, 0, i + 2, 1),
  ),
];

// Verifica los límites del furgón y las intersecciones entre piezas.
const cruza = (a: Item, b: Item) =>
  Math.abs(a.x - b.x) < (a.size[0] + b.size[0]) / 2 - 1e-6 &&
  Math.abs(a.z - b.z) < (a.size[2] + b.size[2]) / 2 - 1e-6 &&
  a.y < b.y + b.size[1] - 1e-6 &&
  b.y < a.y + a.size[1] - 1e-6;
if (ITEMS.length !== CASO.piezas)
  throw new Error("El plan no coincide con el inventario confirmado");
ITEMS.forEach((a, i) => {
  if (
    a.x - a.size[0] / 2 < X0 - 1e-6 ||
    a.x + a.size[0] / 2 > X1 + 1e-6 ||
    a.z - a.size[2] / 2 < Z0 - 1e-6 ||
    a.z + a.size[2] / 2 > Z1 + 1e-6 ||
    a.y + a.size[1] > INT.alto
  ) {
    throw new Error(`Pieza ${i} (${a.tipo}) fuera del furgón`);
  }
  ITEMS.slice(i + 1).forEach((b, j) => {
    if (cruza(a, b))
      throw new Error(
        `Piezas ${i} (${a.tipo}) y ${i + 1 + j} (${b.tipo}) se cruzan`,
      );
  });
});

// Intervalos consecutivos, de la plataforma al fondo. El barrido completo
// (no solo la posición final) debe quedar libre de piezas ya asentadas.
const tiempos = [
  38.64,
  39.27,
  39.68,
  40.16,
  40.6,
  41.0,
  41.36,
  41.68,
  S.cargaLista,
];
const origen = (it: Item) => X0 - it.size[0] / 2 - 0.055;
ITEMS.forEach((it, i) => {
  const distancia = it.x - origen(it);
  const barrido: Item = {
    ...it,
    x: it.x - distancia / 2,
    size: [it.size[0] + distancia, it.size[1], it.size[2]],
  };
  if (it.y !== 0 || ITEMS.slice(0, i).some((otra) => cruza(barrido, otra))) {
    throw new Error(`Trayectoria bloqueada en la pieza ${i + 1}`);
  }
});

const Pieza: React.FC<{ it: Item; s: number }> = ({ it, s }) => {
  const inicio = tiempos[it.t];
  if (s < inicio) return null;
  const avance = ip(
    s,
    [inicio, tiempos[it.t + 1]],
    [0, 1],
    Easing.inOut(Easing.sin),
  );
  const x = origen(it) + avance * (it.x - origen(it));
  return (
    <>
      {avance < 1 && (
        <mesh position={[it.x, 0.004, it.z]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[it.size[0], it.size[2]]} />
          <meshBasicMaterial
            color="#2EE6A6"
            transparent
            opacity={0.82}
            depthWrite={false}
          />
        </mesh>
      )}
      <Sombra
        x={x}
        y={0.005}
        z={it.z}
        ancho={it.size[0] * 0.56}
        fondo={it.size[2] * 0.56}
        opacidad={0.67}
      />
      <group position={[x, 0, it.z]}>
        <group rotation={[0, it.giro ? -Math.PI / 2 : 0, 0]}>
          <Mueble tipo={it.tipo} />
        </group>
        {it.tipo === "caja" && (
          <mesh position={[0, 0.229, 0.26]}>
            <boxGeometry args={[0.225, 0.104, 0.009]} />
            <meshStandardMaterial
              color={it.t < 4 ? "#285986" : it.t === 4 ? "#D06F30" : "#198971"}
            />
          </mesh>
        )}
      </group>
    </>
  );
};

export const Camion3D: React.FC<{
  readonly segundo: number;
  readonly titulo: number;
}> = ({ segundo: s, titulo }) => {
  const orbita = ip(s, [39.1, 42.82], [0, 1], Easing.inOut(Easing.sin));
  const camX = 0.9 + orbita * 3.63;
  const camZ = 9.35 - orbita * 2.13;
  const asentadas = ITEMS.filter((it) => s >= tiempos[it.t + 1]).length;
  const extension =
    ip(s, [39.05, 39.27], [2.42, 0.66], Easing.inOut(Easing.sin)) *
    ip(
      s,
      [S.cargaLista, S.cargaLista + 0.35],
      [1, 0],
      Easing.inOut(Easing.sin),
    );
  const cierre = ip(s, [S.cargaLista, 42.44], [0, 1], Easing.inOut(Easing.sin));
  const entrada = ip(
    s,
    [S.armado + 0.1, S.armado + 0.34],
    [0, 1],
    Easing.inOut(Easing.sin),
  );
  const viaje = s >= S.unViaje;

  return (
    <AbsoluteFill style={{ opacity: entrada, fontFamily: FUENTE_TEXTO }}>
      <div
        style={{
          position: "absolute",
          left: 604,
          top: 92,
          transform: `translateX(${44 * (1 - entrada)}px)`,
        }}
      >
        <ThreeCanvas
          width={1310}
          height={813}
          camera={{ position: [camX, 3.7, camZ], fov: 31, near: 0.1, far: 80 }}
        >
          <Luces />
          <CamLook
            x={camX}
            z={camZ}
            foco={ip(
              s,
              [39.03, 39.72],
              [-0.29, 0.65],
              Easing.inOut(Easing.sin),
            )}
          />
          <Furgon extension={extension} cierre={cierre} />
          {ITEMS.map((it, i) => (
            <Pieza key={i} it={it} s={s} />
          ))}
        </ThreeCanvas>
      </div>
      <div
        style={{
          position: "absolute",
          left: 800,
          top: 102,
          width: 925,
          textAlign: "center",
          fontSize: 45,
          fontWeight: 700,
          color: s >= S.pedidoListo ? "#77E4C7" : COLOR.crema,
          opacity: 1 - titulo,
        }}
      >
        {s >= S.pedidoListo
          ? "✓ Camión solicitado"
          : s >= S.pedido
            ? "Pide el camión"
            : s >= S.pdfListo
              ? "✓ PDF listo"
              : "Genera el PDF"}
      </div>
      <div
        style={{
          position: "absolute",
          left: 123,
          top: 315,
          width: 555,
          opacity: Math.max(0, 2 * titulo - 1),
        }}
      >
        <div style={{ color: COLOR.naranja, fontSize: 28, fontWeight: 800 }}>
          Plan de carga · 10 pies
        </div>
        <div
          style={{
            fontFamily: FUENTE_TITULO,
            fontSize: 90,
            fontWeight: 750,
            lineHeight: 1.02,
            marginTop: 19,
            color: COLOR.crema,
          }}
        >
          {viaje ? "1 solo viaje" : "8 piezas"}
        </div>
        <div style={{ color: COLOR.crema, fontSize: 32, marginTop: 24 }}>
          Lo más pesado junto a la cabina
        </div>
      </div>
      <div
        style={{
          position: "absolute",
          left: 910,
          bottom: 100,
          width: 660,
          color: COLOR.crema,
          opacity: ip(s, [S.armado + 0.16, S.armado + 0.31], [0, 1]),
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontSize: 34,
            fontWeight: 750,
          }}
        >
          <span>Piezas acomodadas</span>
          <span
            style={{ color: "#57EBC0", fontVariantNumeric: "tabular-nums" }}
          >
            {asentadas} / {ITEMS.length}
          </span>
        </div>
        <div
          style={{
            marginTop: 15,
            height: 7,
            background: "#495772",
            borderRadius: 5,
          }}
        >
          <div
            style={{
              width: `${(100 * asentadas) / ITEMS.length}%`,
              background: "#2EE6A6",
              height: 7,
              borderRadius: 5,
            }}
          />
        </div>
      </div>
    </AbsoluteFill>
  );
};

const CamLook: React.FC<{
  readonly x: number;
  readonly z: number;
  foco: number;
}> = ({ x, z, foco }) => {
  const camera = useThree((state) => state.camera);
  useLayoutEffect(() => {
    camera.position.set(x, 3.44, z);
    camera.lookAt(foco, 0.56, 0);
    camera.updateMatrixWorld();
  }, [camera, x, z, foco]);
  return null;
};
