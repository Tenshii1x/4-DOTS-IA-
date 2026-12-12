import React from "react";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { Sombra } from "../../three/escena_problema/Personajes";

type V = [number, number, number];
const tinta = "#243448",
  metal = "#A8B6C2",
  marfil = "#F4F3E9",
  naranja = "#F78334",
  vidrio = "#234661";
const paneles = new Map<string, RoundedBoxGeometry>();
const Panel: React.FC<{
  p: V;
  d: V;
  c: string;
  giro?: V;
  r?: number;
  alpha?: number;
}> = ({ p, d, c, giro, r = 0, alpha = 1 }) => {
  const id = [...d, r].join("/");
  if (r && !paneles.has(id))
    paneles.set(id, new RoundedBoxGeometry(...d, 2, r));
  return (
    <mesh
      position={p}
      rotation={giro}
      geometry={r ? paneles.get(id) : undefined}
    >
      {!r && <boxGeometry args={d} />}
      <meshStandardMaterial
        color={c}
        roughness={0.55}
        transparent={alpha < 1}
        opacity={alpha}
        depthWrite={alpha === 1}
      />
    </mesh>
  );
};

const Rueda: React.FC<{ x: number; lado: number }> = ({ x, lado: k }) => (
  <group position={[x, -0.44, k * 0.82]}>
    <Sombra x={0} y={-0.332} z={0} ancho={0.43} fondo={0.22} opacidad={0.94} />
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.335, 0.335, 0.225, 36]} />
      <meshStandardMaterial color="#121923" roughness={0.95} />
    </mesh>
    {[0.272, 0.189, 0.133, 0.067].map((radius, i) => (
      <mesh
        key={i}
        position={[0, 0, k * (0.112 + i * 0.009)]}
        rotation={[Math.PI / 2, 0, 0]}
      >
        <cylinderGeometry args={[radius, radius, 0.016, 32]} />
        <meshStandardMaterial
          color={["#202938", metal, "#4B5D70", "#DEE4EA"][i]}
        />
      </mesh>
    ))}
    {Array.from({ length: 6 }, (_, i) => (
      <mesh
        key={i}
        position={[
          0.099 * Math.cos((i * Math.PI) / 3),
          0.099 * Math.sin((i * Math.PI) / 3),
          k * 0.145,
        ]}
      >
        <sphereGeometry args={[0.015, 8, 6]} />
        <meshStandardMaterial color="#F9FAFE" />
      </mesh>
    ))}
    <mesh position={[0, 0, 0.06 * k]}>
      <torusGeometry args={[0.38, 0.041, 8, 36, Math.PI]} />
      <meshStandardMaterial color={tinta} />
    </mesh>
    <Panel d={[0.042, 0.31, 0.25]} p={[-0.378, -0.138, 0]} c={tinta} />
  </group>
);

const Cabina = () => (
  <group>
    <Panel d={[1.56, 0.62, 1.82]} p={[2.42, 0.25, 0]} c={naranja} r={0.09} />
    <Panel d={[0.22, 0.82, 1.77]} p={[1.78, 0.91, 0]} c={naranja} r={0.045} />
    <Panel d={[1.27, 0.15, 1.85]} p={[2.245, 1.412, 0]} c={naranja} r={0.06} />
    <Panel
      d={[0.079, 0.975, 1.71]}
      p={[2.988, 0.95, 0]}
      giro={[0, 0, 0.386]}
      c={vidrio}
      r={0.032}
    />
    <Panel
      d={[0.01, 0.081, 1.61]}
      p={[2.947, 1.17, 0]}
      giro={[0, 0, 0.386]}
      c="#5681A0"
    />
    <Panel d={[0.12, 0.31, 1.02]} p={[3.18, 0.248, 0]} c={tinta} r={0.035} />
    {[0.18, 0.26, 0.34].map((y) => (
      <Panel key={y} d={[0.02, 0.019, 0.89]} p={[3.247, y, 0]} c={metal} />
    ))}
    <Panel d={[0.19, 0.18, 1.91]} p={[3.188, -0.034, 0]} c={tinta} r={0.04} />
    <Panel d={[0.03, 0.085, 0.41]} p={[3.29, -0.02, 0]} c={marfil} />
    {[-1, 1].map((k) => (
      <group key={k}>
        <Panel
          d={[1.04, 0.68, 0.05]}
          p={[2.332, 0.956, 0.874 * k]}
          c={vidrio}
          r={0.024}
        />
        <Panel
          d={[0.297, 0.666, 0.032]}
          p={[2.852, 0.922, 0.87 * k]}
          c={vidrio}
          giro={[0, 0, 0.38]}
        />
        <Panel
          d={[1.115, 0.092, 0.078]}
          p={[2.29, 1.33, 0.891 * k]}
          c={naranja}
        />
        <Panel d={[0.33, 0.21, 0.032]} p={[2.954, 0.65, 0.87 * k]} c={vidrio} />
        <Panel
          d={[0.076, 0.99, 0.1]}
          p={[2.972, 0.95, 0.855 * k]}
          giro={[0, 0, 0.386]}
          c={naranja}
        />
        <Panel
          d={[0.067, 0.82, 0.09]}
          p={[2.68, 0.952, 0.896 * k]}
          c={naranja}
        />
        <Panel
          d={[1.38, 0.109, 0.082]}
          p={[2.45, 0.563, 0.886 * k]}
          c={naranja}
        />
        <Panel
          d={[0.94, 0.505, 0.025]}
          p={[2.237, 0.288, 0.917 * k]}
          c="#A54F21"
          r={0.01}
        />
        <Panel
          d={[0.91, 0.48, 0.03]}
          p={[2.237, 0.288, 0.923 * k]}
          c="#FF913F"
          r={0.014}
        />
        <Panel
          d={[0.176, 0.047, 0.043]}
          p={[1.949, 0.428, 0.95 * k]}
          c={tinta}
          r={0.019}
        />
        <Panel
          d={[0.58, 0.085, 0.32]}
          p={[1.948, -0.099, 0.817 * k]}
          c={metal}
        />
        <Panel
          d={[0.054, 0.05, 0.288]}
          p={[2.984, 0.707, 0.987 * k]}
          c={tinta}
        />
        <Panel
          d={[0.135, 0.287, 0.128]}
          p={[2.973, 0.817, 1.123 * k]}
          c={tinta}
          r={0.034}
        />
        <Panel
          d={[0.018, 0.223, 0.091]}
          p={[2.904, 0.817, 1.123 * k]}
          c={metal}
        />
        <Panel
          d={[0.074, 0.18, 0.29]}
          p={[3.19, 0.243, 0.694 * k]}
          c="#FFF3CC"
          r={0.03}
        />
        <Panel
          d={[0.074, 0.055, 0.29]}
          p={[3.19, 0.375, 0.694 * k]}
          c="#FBA239"
        />
        <Panel
          d={[0.055, 0.032, 0.615]}
          p={[3.157, 0.666, 0.393 * k]}
          c={tinta}
          giro={[0.09, 0, 0.386]}
        />
      </group>
    ))}
  </group>
);

export const Furgon: React.FC<{ extension: number; cierre: number }> = ({
  extension,
  cierre,
}) => (
  <group>
    <Sombra
      x={0.78}
      y={-0.775}
      z={0}
      ancho={3.15}
      fondo={1.34}
      opacidad={0.78}
    />
    <Panel d={[4.76, 0.185, 1.34]} p={[0.82, -0.211, 0]} c={tinta} />
    <Panel
      d={[1.05, 0.28, 0.55]}
      p={[0.47, -0.32, 0.601]}
      c="#617387"
      r={0.06}
    />
    <Panel d={[0.115, 0.151, 1.995]} p={[-1.6, -0.189, 0]} c={metal} />
    {[-1, 1].map((k) => (
      <group key={k}>
        <Panel
          d={[0.04, 0.105, 0.32]}
          p={[-1.67, -0.19, k * 0.71]}
          c="#C93135"
        />
        {[-0.85, 2.634].map((x) => (
          <Rueda key={x} x={x} lado={k} />
        ))}
      </group>
    ))}
    <Cabina />
    <Panel d={[3.17, 0.126, 2.02]} p={[0, -0.063, 0]} c={metal} />
    <Panel d={[3.05, 0.021, 1.9]} p={[0, -0.01, 0]} c="#D7B98C" />
    <Panel d={[3.15, 1.85, 0.06]} p={[0, 0.925, -0.98]} c={marfil} />
    <Panel d={[0.06, 1.85, 1.96]} p={[1.555, 0.925, 0]} c={marfil} />
    {[0.33, 0.95, 1.48].map((y) => (
      <Panel key={y} d={[3.05, 0.047, 0.018]} p={[0, y, -0.94]} c={metal} />
    ))}
    {[-1, 1].map((k) => (
      <group key={k}>
        {[-1.555, 1.555].map((x) => (
          <Panel
            key={x}
            d={[0.073, 1.86, 0.078]}
            p={[x, 0.929, 0.987 * k]}
            c={marfil}
          />
        ))}
        <Panel d={[3.19, 0.09, 0.083]} p={[0, 1.853, 0.99 * k]} c={marfil} />
        <Panel d={[3.18, 0.052, 0.033]} p={[0, -0.038, 1.01 * k]} c={naranja} />
        <Panel d={[3.17, 0.029, 0.018]} p={[0, 1.84, 1.033 * k]} c={naranja} />
      </group>
    ))}
    {/* Corte lateral y techo translúcido para mantener visible el inventario. */}
    <Panel d={[3.16, 0.043, 1.94]} p={[0, 1.88, 0]} c="#D1E8F9" alpha={0.24} />
    <Panel
      d={[3.05, 1.8, 0.014]}
      p={[0, 0.91, 0.977]}
      c="#B2E3FD"
      alpha={0.048}
    />
    <Panel d={[0.086, 0.1, 1.986]} p={[-1.555, 1.85, 0]} c={metal} />
    <Panel d={[0.086, 0.1, 1.986]} p={[1.555, 1.85, 0]} c={marfil} />
    {cierre > 0 && (
      <group>
        <Panel
          d={[0.045, 1.81 * cierre, 1.9]}
          p={[-1.554, 1.81 * (1 - cierre / 2), 0]}
          c="#B9C8D1"
        />
        <Panel
          d={[0.059, 0.044, 1.91]}
          p={[-1.555, 1.81 * (1 - cierre), 0]}
          c={tinta}
        />
      </group>
    )}
    {extension > 0 && (
      <group position={[-1.525 - extension / 2, -0.041, 0]}>
        <Panel d={[extension, 0.082, 1.89]} p={[0, 0, 0]} c="#96ABBA" />
        <Panel d={[extension, 0.048, 0.025]} p={[0, 0, 0.95]} c={naranja} />
      </group>
    )}
  </group>
);
