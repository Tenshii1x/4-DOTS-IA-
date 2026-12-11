import { ThreeCanvas } from "@remotion/three";
import React from "react";
import { useCurrentFrame } from "remotion";
import { Camion, Caja, Cama, Casa, Cocina, Comoda, Escritorio, Lampara, Lavadora, MEDIDAS, Persona, Planta, Refrigeradora, Ropero, Silla, Sillon, Sofa, Television, Mesa } from "../three/modelos";

const ITEMS = [Sofa,Sillon,Cama,Ropero,Comoda,Mesa,Silla,Television,Refrigeradora,Lavadora,Cocina,Lampara,Planta,Escritorio,Caja,Casa,Persona];
export const VistaModelos: React.FC = () => {
  const frame = useCurrentFrame();
  const cols = 5;
  return <div style={{ width:1920,height:1080,background:"#E8E5DE",fontFamily:"Arial, sans-serif",overflow:"hidden" }}>
    <div style={{position:"absolute",zIndex:2,left:54,top:28,color:"#13213C",fontSize:26,fontWeight:700}}>COTIZA CARGA · BIBLIOTECA 3D PROCEDURAL</div>
    <ThreeCanvas width={1920} height={1080} orthographic camera={{position:[10,12,15],zoom:88,near:.1,far:100}}>
      <color attach="background" args={["#E8E5DE"]}/><ambientLight intensity={1.15}/><directionalLight position={[6,12,8]} intensity={2} castShadow/><directionalLight position={[-6,7,-5]} intensity={.55} color="#B8D6FF"/>
      <mesh rotation={[-Math.PI/2,0,0]} position={[0,-.015,0]}><planeGeometry args={[40,30]}/><meshStandardMaterial color="#E8E5DE" roughness={1}/></mesh>
      {ITEMS.map((Model,i)=>{ const x=(i%cols-2)*2.85, z=(Math.floor(i/cols)-1.5)*2.3; const key=Model===Caja?"CajaMediana":Model===Casa?"Casa":Model.name; const d=MEDIDAS[key]||[1,1,1]; const factor=Math.min(.9,1.45/Math.max(d[0],d[1],d[2])); return <group key={i} position={[x,0,z]} scale={factor}><Model position={[0,0,0]} {...(Model===Caja?{tamano:"mediana" as const}: {})}/><mesh position={[0,.012,0]} rotation={[-Math.PI/2,0,0]}><circleGeometry args={[1.12,32]}/><meshStandardMaterial color="#D7D2C8" roughness={1}/></mesh></group>;})}
      <group position={[5.3,0,4.7]} scale={.34}><Camion puertaAbierta={.28} corte><Caja tamano="mediana" position={[-.6,.4,0]}/></Camion></group>
      <group rotation={[0,Math.sin(frame/70)*.035,0]}/>
    </ThreeCanvas>
    <div style={{position:"absolute",left:48,right:48,bottom:25,padding:"13px 18px",borderRadius:12,background:"rgba(244,241,234,.94)",color:"#13213C",fontSize:14,lineHeight:1.7,fontWeight:600}}>Sofá · Sillón · Cama · Ropero · Cómoda · Mesa · Silla · Televisión · Refrigeradora · Lavadora · Cocina · Lámpara · Planta · Escritorio · Caja · Casa · Persona · Camión<br/><span style={{fontWeight:400,color:"#596274"}}>Escala de revisión ajustada · medidas reales en src/three/modelos</span></div>
  </div>;
};
