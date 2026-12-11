import React from "react";
import { Bloque } from "./Muebles";
import { PISO_FURGON, TRASERA, type V3 } from "./linea";
import { RoundedBox as FormaRedondeada } from "../RoundedBox";

const RoundedBox: React.FC<{ size: V3; position: V3; rotation?: V3; radius: number; color: string }> =
  ({ size, position, rotation, radius, color }) => (
    <group position={position} rotation={rotation}>
      <FormaRedondeada width={size[0]} height={size[1]} depth={size[2]} radius={Math.min(radius, size[0] / 2, size[1] / 2)} curveSegments={4} position={[-size[0] / 2, -size[1] / 2, -size[2] / 2]}>
        <meshStandardMaterial color={color} roughness={.57} />
      </FormaRedondeada>
    </group>
  );

const Rueda: React.FC<{ pos: V3; rodar: number }> = ({ pos, rodar }) => (
  <group position={pos} rotation={[0, 0, rodar]}>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[.27, .27, .218, 32]} />
      <meshStandardMaterial color="#141922" roughness={.92} />
    </mesh>
    {[-1, 1].map((lado) => (
      <group key={lado} position={[0, 0, lado * .112]}>
        <mesh rotation={[0, lado > 0 ? 0 : Math.PI, 0]}>
          <torusGeometry args={[.202, .013, 8, 32]} />
          <meshStandardMaterial color="#2B3445" />
        </mesh>
        <mesh rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[.132, .132, .025, 20]} />
          <meshStandardMaterial color="#B4C1CF" metalness={.32} roughness={.4} />
        </mesh>
        {Array.from({ length: 5 }, (_, i) => (
          <Bloque key={i} pos={[Math.sin(i * Math.PI * .4) * .091, Math.cos(i * Math.PI * .4) * .091, lado * .017]} size={[.026, .026, .008]} color="#43536B" />
        ))}
      </group>
    ))}
  </group>
);

export const CamionCorte: React.FC<{ puerta: number; rodar: number; freno: boolean; children?: React.ReactNode }> =
  ({ puerta, rodar, freno, children }) => (
    <group>
      <Bloque size={[4.01, .18, 1.16]} pos={[0, .42, 0]} color="#283548" />
      <Bloque size={[2.74, .075, 1.47]} pos={[-.485, PISO_FURGON - .0375, 0]} color="#827E77" />
      {Array.from({ length: 9 }, (_, i) => (
        <Bloque key={i} size={[2.65, .003, .009]} pos={[-.48, PISO_FURGON + .002, (i - 4) * .15]} color="#A19A89" />
      ))}
      {[-1, 1].map((lado) => (
        <group key={lado}>
          <Bloque size={[2.76, 1.56, .044]} pos={[-.482, 1.344, lado * .735]} color="#D3DBDE" />
          <Bloque size={[2.76, .15, .012]} pos={[-.482, .808, lado * .761]} color="#FF9B5C" />
          <Bloque size={[2.65, .036, .027]} pos={[-.47, 1.08, lado * .706]} color="#656D74" />
          {[.72, -.05, -.83, -1.66].map((x) =>
            <Bloque key={x} size={[.045, 1.46, .021]} pos={[x, 1.323, lado * .703]} color="#A9B3B9" />
          )}
          <Bloque size={[.062, 1.55, .067]} pos={[-TRASERA, 1.34, lado * .73]} color="#929FA9" />
          <Bloque size={[.055, .12, .11]} pos={[-1.98, .488, lado * .62]} color={freno ? "#FF493B" : "#9E403D"} />
          <group position={[-TRASERA - .031, 1.34, lado * .719]} rotation={[0, lado * puerta, 0]}>
            <Bloque size={[.043, 1.459, .705]} pos={[0, 0, -lado * .35]} color="#C1CBD1" />
            <Bloque size={[.067, 1.38, .025]} pos={[0, 0, -lado * .621]} color="#6D8292" />
            <Bloque size={[.078, .032, .12]} pos={[0, -.19, -lado * .597]} color="#45566B" />
            {[-.48, .48].map((y) => <Bloque key={y} size={[.069, .065, .15]} pos={[0, y, -lado * .055]} color="#7E8E9B" />)}
          </group>
        </group>
      ))}
      <Bloque size={[.052, 1.54, 1.46]} pos={[.884, 1.34, 0]} color="#A7B3BE" />
      <Bloque size={[2.78, .068, 1.51]} pos={[-.482, 2.115, 0]} color="#DEE4E5" />
      {[.63, -.22, -1.15, -1.78].map((x) => (
        <Bloque key={x} size={[.035, .03, 1.39]} pos={[x, 2.066, 0]} color="#68788B" />
      ))}
      <Bloque size={[.3, .011, .225]} pos={[-.93, 2.043, 0]} color="#FFF2CE" />
      <Bloque size={[.12, .105, 1.38]} pos={[-1.95, .348, 0]} color="#303B4A" />
      <RoundedBox size={[1.19, .79, 1.39]} position={[1.49, .834, 0]} radius={.095} color="#E68B51" />
      <RoundedBox size={[.97, .67, 1.31]} position={[1.385, 1.411, 0]} radius={.079} color="#FF9B5C" />
      <RoundedBox size={[.044, .38, 1.115]} position={[1.877, 1.466, 0]} rotation={[0, 0, .14]} radius={.02} color="#385872" />
      <Bloque size={[.019, .32, .024]} pos={[1.9, 1.45, 0]} color="#23374C" rot={[0, 0, .14]} />
      <Bloque size={[.081, .122, .68]} pos={[2.08, .815, 0]} color="#28364A" />
      <Bloque size={[.136, .123, 1.33]} pos={[2.07, .561, 0]} color="#617083" />
      {[-1, 1].map((lado) => (
        <group key={lado}>
          <RoundedBox size={[.58, .36, .028]} position={[1.469, 1.48, lado * .661]} radius={.025} color="#49687F" />
          <Bloque size={[.31, .019, .008]} pos={[1.39, 1.61, lado * .678]} color="#829EB2" rot={[0, 0, -.12]} />
          <Bloque size={[.136, .029, .027]} pos={[1.164, 1.19, lado * .7]} color="#3F4959" />
          <Bloque size={[.015, .59, .015]} pos={[1.103, .991, lado * .7]} color="#A56244" />
          <Bloque size={[.07, .035, .224]} pos={[1.82, 1.393, lado * .75]} color="#293748" />
          <RoundedBox size={[.11, .169, .079]} position={[1.84, 1.444, lado * .875]} radius={.026} color="#293748" />
          <RoundedBox size={[.039, .154, .245]} position={[2.085, .859, lado * .509]} radius={.017} color="#FFF0D3" />
          <Rueda pos={[1.43, .27, lado * .61]} rodar={rodar} />
          <Rueda pos={[-1.27, .27, lado * .61]} rodar={rodar} />
        </group>
      ))}
      {children}
    </group>
  );
