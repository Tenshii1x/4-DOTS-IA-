import { jsPDF } from 'jspdf'
import type { Quote } from './api'

export function downloadDemoQuotePdf(quote: Quote, origin: string, destination: string, serviceType: string) {
  const pdf = new jsPDF({ unit: 'mm', format: 'a4' })
  const pageWidth = pdf.internal.pageSize.getWidth()
  pdf.setFillColor(11, 49, 88)
  pdf.rect(0, 0, pageWidth, 35, 'F')
  pdf.setTextColor(255, 255, 255)
  pdf.setFont('helvetica', 'bold')
  pdf.setFontSize(19)
  pdf.text('Cotiza Carga', 16, 17)
  pdf.setFont('helvetica', 'normal')
  pdf.setFontSize(9)
  pdf.text('Mudanzas y Transporte Inteligente', 16, 24)
  pdf.setTextColor(25, 53, 84)
  pdf.setFont('helvetica', 'bold')
  pdf.setFontSize(17)
  pdf.text('Cotizacion de servicio', 16, 49)
  pdf.setFont('helvetica', 'normal')
  pdf.setFontSize(10)
  pdf.text(`Referencia: ${quote.id}`, 16, 58)
  pdf.text(`Fecha: ${quote.createdAt || new Date().toLocaleDateString('es-CR')}`, 16, 64)
  pdf.text(`Servicio: ${serviceType}`, 16, 70)
  pdf.setDrawColor(220, 229, 239)
  pdf.line(16, 77, pageWidth - 16, 77)
  pdf.setFont('helvetica', 'bold')
  pdf.text('Origen', 16, 88)
  pdf.text('Destino', pageWidth / 2 + 5, 88)
  pdf.setFont('helvetica', 'normal')
  pdf.text(origin, 16, 95, { maxWidth: 80 })
  pdf.text(destination, pageWidth / 2 + 5, 95, { maxWidth: 80 })
  pdf.setFont('helvetica', 'bold')
  pdf.text('Inventario confirmado', 16, 110)
  let y = 119
  pdf.setFont('helvetica', 'normal')
  for (const item of quote.inventory || []) {
    if (y > 235) { pdf.addPage(); y = 20 }
    pdf.text(item.name, 18, y)
    pdf.text(`x ${item.quantity}`, pageWidth - 22, y, { align: 'right' })
    pdf.setDrawColor(235, 240, 245)
    pdf.line(16, y + 2, pageWidth - 16, y + 2)
    y += 8
  }
  y += 7
  pdf.setFont('helvetica', 'bold')
  pdf.text('Resumen de traslado', 16, y)
  y += 9
  pdf.setFont('helvetica', 'normal')
  pdf.text(`Volumen estimado: ${quote.volumeM3} m3`, 16, y)
  pdf.text(`Peso estimado: ${quote.weightKg.toLocaleString('es-CR')} kg`, 105, y)
  y += 9
  pdf.text(`Vehiculo recomendado: ${quote.vehicle} (${quote.vehicleCapacityM3 ?? 16} m3)`, 16, y)
  y += 8
  pdf.text(`Ayudantes sugeridos: ${quote.helpers} personas`, 16, y)
  y += 12
  pdf.setFillColor(238, 248, 242)
  pdf.roundedRect(16, y - 6, pageWidth - 32, 22, 3, 3, 'F')
  pdf.setTextColor(25, 105, 68)
  pdf.setFont('helvetica', 'bold')
  pdf.text('Rango de precio estimado', 21, y + 2)
  const currency = quote.currency === 'USD' ? 'US$' : 'CRC '
  pdf.text(`${currency}${quote.minPrice.toLocaleString('en-US')} - ${currency}${quote.maxPrice.toLocaleString('en-US')}`, pageWidth - 21, y + 2, { align: 'right' })
  pdf.setTextColor(105, 119, 136)
  pdf.setFont('helvetica', 'normal')
  pdf.setFontSize(8)
  pdf.text('Estimacion de demostracion. El precio final debe ser confirmado por el proveedor.', 16, 281, { maxWidth: pageWidth - 32 })
  pdf.save(`${quote.id}.pdf`)
}
