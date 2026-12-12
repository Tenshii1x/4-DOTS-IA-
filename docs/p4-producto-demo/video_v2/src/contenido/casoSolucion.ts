// Caso COT-DEMO-C3 confirmado. Referencia: casos_demo/esperados/c3_sala-cajas-01_i2.json.
const inventario = [
  { cantidad: 1, medidasCm: [228, 95, 83], kg: 70 },
  { cantidad: 1, medidasCm: [40, 40, 160], kg: 5 },
  { cantidad: 2, medidasCm: [50, 40, 40], kg: 9, contenido: "ropa" },
  { cantidad: 2, medidasCm: [50, 40, 40], kg: 40, contenido: "libros" },
  { cantidad: 1, medidasCm: [50, 40, 40], kg: 15, contenido: "utensilios" },
  { cantidad: 1, medidasCm: [50, 40, 40], kg: 9, contenido: "varios" },
];

const cajas = inventario.filter(({ contenido }) => contenido !== undefined);
export const CASO = {
  respuesta: cajas.map(({ cantidad, contenido }) => `${cantidad} de ${contenido}`).join(" · "),
  cajas: cajas.reduce((total, { cantidad }) => total + cantidad, 0),
  piezas: inventario.reduce((total, { cantidad }) => total + cantidad, 0),
  m3: inventario.reduce((total, { cantidad, medidasCm: [l, a, h] }) =>
    total + cantidad * l * a * h / 1e6, 0).toFixed(2).replace(".", ","),
  kg: inventario.reduce((total, { cantidad, kg }) => total + cantidad * kg, 0),
};
