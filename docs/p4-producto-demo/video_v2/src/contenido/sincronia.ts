// Segundos absolutos. Referencia de palabra a palabra: out/analisis/voz_prefinal_palabras.json.
// Los anticipos de montaje preparan la acción antes de la palabra correspondiente.
export const PARRAFOS_VOZ = [0.6, 22.2, 43.2, 58.0, 70.2, 97.4, 109.6] as const;

export const PROBLEMA = {
  unaSalida: 1.6,
  llegaCamion: 3.68,
  sofaNoPasa: 5.24,
  cajas: 6.48,
  caeCaja: 7.42,
  viajeUno: 8.19,
  viajeDos: 8.69,
  huecosPlano: 9.8,
  huecos: 9.92,         // Entran durante «Cajas tiradas» y se sostienen hasta «cabían».
  tresViajes: 13.60,
  acomodo: 14.05,
  reloj: 16.50,
  subeCosto: 18.27,
  costoIncierto: 20.0,
  levantaCelular: 21.10,
} as const;

export const SOLUCION = {
  fotografia: 23.96,
  reconoce: 26.42,
  pregunta: 28.87,
  respuesta: 29.68,
  calcula: 30.74,
  recomienda: 32.45,
  precio: 34.87,
  revisa: 37.40,
  pdf: 38.46,
  pdfListo: 38.91,
  armado: 38.40,       // El corte del furgón entra junto al teléfono.
  pedido: 40.02,
  pedidoListo: 40.46,
  cargaLista: 41.96,
  unViaje: 42.02,
} as const;

export const IMPACTO = { mudanza: 98.55, flete: 100.95, retorno: 103.0, conexion: 104.25 } as const;
export const CIERRE = { frase: 110.81, equipo: 113.86 } as const;
