import { useThree } from "@react-three/fiber";
import { Video } from "@remotion/media";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  continueRender,
  delayRender,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { CanvasTexture } from "three";
import { ETIQUETAS } from "../contenido/etiquetas";
import { PHONE_CURVE_SEGMENTS, PHONE_SHININESS, PhoneLayout } from "../helpers/layout";
import { roundedRect } from "../helpers/rounded-rectangle";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../tema";
import { RoundedBox } from "./RoundedBox";

// Celular 3D basado en la plantilla oficial de Remotion + Three.
// - Con `videoSrc`: la pantalla muestra el video (textura que se actualiza en cada frame).
// - Sin `videoSrc`: la pantalla muestra un aviso de espacio reservado.
// Toda la animación sale de useCurrentFrame().
export const Celular: React.FC<{
  readonly layout: PhoneLayout;
  readonly videoSrc: string | null;
  readonly anchoTextura: number;
  readonly altoTextura: number;
}> = ({ layout, videoSrc, anchoTextura, altoTextura }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Entrada: sube y da media vuelta. Luego se balancea suave para que la pantalla se lea.
  const entrada = spring({ frame, fps, config: { damping: 200, mass: 2.5 } });
  const giroEntrada = interpolate(entrada, [0, 1], [-Math.PI * 0.9, 0]);
  const balanceo = Math.sin(frame / 75) * 0.16;
  const cabeceo = Math.sin(frame / 110) * 0.05;
  const subida = interpolate(entrada, [0, 1], [-3, 0]);

  const geometriaPantalla = useMemo(
    () =>
      roundedRect({
        width: layout.screen.width,
        height: layout.screen.height,
        radius: layout.screen.radius,
      }),
    [layout.screen.height, layout.screen.radius, layout.screen.width],
  );

  const [lienzo] = useState(() => {
    const c = document.createElement("canvas");
    c.width = anchoTextura;
    c.height = altoTextura;
    return c;
  });
  const [ctx] = useState(() => {
    const c = lienzo.getContext("2d");
    if (!c) {
      throw new Error("No se pudo crear el lienzo de la pantalla");
    }
    return c;
  });
  const [textura] = useState(() => {
    const t = new CanvasTexture(lienzo);
    // La geometría usa UV = coordenadas del mundo; escalamos a [0,1].
    t.repeat.y = 1 / layout.screen.height;
    t.repeat.x = 1 / layout.screen.width;
    return t;
  });

  const { invalidate, advance } = useThree();

  // Aviso de espacio reservado (solo si no hay video).
  const [handle] = useState(() =>
    videoSrc ? null : delayRender("Dibujando aviso del recorrido"),
  );
  useEffect(() => {
    if (videoSrc || handle === null) {
      return;
    }
    const w = lienzo.width;
    const h = lienzo.height;
    const u = Math.min(w, h) / 100; // unidad relativa
    Promise.all([
      document.fonts.load(`700 ${Math.round(u * 8)}px ${FUENTE_TITULO}`),
      document.fonts.load(`500 ${Math.round(u * 4)}px ${FUENTE_TEXTO}`),
    ])
      .catch(() => undefined)
      .then(() => {
        const grad = ctx.createLinearGradient(0, 0, 0, h);
        grad.addColorStop(0, COLOR.marinoClaro);
        grad.addColorStop(1, COLOR.marinoProfundo);
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, w, h);

        // marco punteado
        ctx.setLineDash([u * 3, u * 2.2]);
        ctx.lineWidth = u * 0.9;
        ctx.strokeStyle = COLOR.naranja;
        const m = u * 7;
        ctx.strokeRect(m, m, w - 2 * m, h - 2 * m);
        ctx.setLineDash([]);

        // icono de "play"
        const cx = w / 2;
        const cy = h * 0.36;
        const r = u * 14;
        ctx.fillStyle = COLOR.naranja;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = COLOR.marino;
        ctx.beginPath();
        ctx.moveTo(cx - r * 0.32, cy - r * 0.45);
        ctx.lineTo(cx - r * 0.32, cy + r * 0.45);
        ctx.lineTo(cx + r * 0.5, cy);
        ctx.closePath();
        ctx.fill();

        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = COLOR.crema;
        ctx.font = `700 ${Math.round(u * 8)}px ${FUENTE_TITULO}`;
        ETIQUETAS.avisoRecorrido.forEach((linea, i) => {
          ctx.fillText(linea, cx, h * 0.56 + i * u * 10.5);
        });
        ctx.fillStyle = COLOR.naranja;
        ctx.font = `600 ${Math.round(u * 5)}px ${FUENTE_TEXTO}`;
        ctx.fillText(ETIQUETAS.rutaRecorrido, cx, h * 0.56 + ETIQUETAS.avisoRecorrido.length * u * 10.5 + u * 4);

        textura.needsUpdate = true;
        // Al renderizar, R3F no dibuja solo (frameloop "never"): forzamos un cuadro.
        invalidate();
        advance(performance.now());
        continueRender(handle);
      });
  }, [advance, ctx, handle, invalidate, lienzo, textura, videoSrc]);

  const alFrameDeVideo = useCallback(
    (f: CanvasImageSource) => {
      ctx.drawImage(f, 0, 0, lienzo.width, lienzo.height);
      textura.needsUpdate = true;
      invalidate();
      // Al renderizar, el cuadro de video llega después de que R3F dibujó: redibujar.
      advance(performance.now());
    },
    [ctx, lienzo, textura, invalidate, advance],
  );

  return (
    <group
      scale={entrada}
      rotation={[cabeceo, giroEntrada + balanceo, 0]}
      position={[0, subida + 0.12, 0]}
    >
      {videoSrc ? (
        <Video src={videoSrc} onVideoFrame={alFrameDeVideo} headless muted />
      ) : null}
      <RoundedBox
        radius={layout.phone.radius}
        depth={layout.phone.thickness}
        curveSegments={PHONE_CURVE_SEGMENTS}
        position={layout.phone.position}
        width={layout.phone.width}
        height={layout.phone.height}
      >
        <meshPhongMaterial color="#2A3550" shininess={PHONE_SHININESS} />
      </RoundedBox>
      <mesh position={layout.screen.position}>
        <shapeGeometry args={[geometriaPantalla]} />
        <meshBasicMaterial color={0xffffff} toneMapped={false} map={textura} />
      </mesh>
    </group>
  );
};
