const base = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1').replace(/\/$/, '')
const keyFor = (question) => question.normalize('NFKC').trim().replace(/\s+/g, ' ').toLocaleLowerCase('es')

export async function getHealth() {
  const response = await fetch(`${base}/health`)
  const body = await response.json()
  if (!response.ok && response.status !== 503) throw new Error('No se pudo consultar el estado de la API')
  return body
}

export async function ask(question, { force = false } = {}) {
  const key = keyFor(question)
  if (!force) {
    try {
      const cached = JSON.parse(localStorage.getItem('techstore-query-cache') || '{}')[key]
      if (cached) return { ...cached, fromCache: true }
    } catch { /* Ignore malformed local cache. */ }
  }
  const response = await fetch(`${base}/queries`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok && !body.question) throw new Error(body.detail || 'No pudimos completar la consulta.')
  const result = { ...body, fromCache: false }
  try {
    const cache = JSON.parse(localStorage.getItem('techstore-query-cache') || '{}')
    cache[key] = result
    localStorage.setItem('techstore-query-cache', JSON.stringify(cache))
  } catch { /* Caching is optional when storage is unavailable or full. */ }
  return result
}

export const suggestions = [
  '¿Qué productos generaron más ingresos?',
  '¿Cómo cambiaron las ventas por mes durante el último año?',
  '¿Qué participación tienen los métodos de pago en las ventas?',
  '¿Qué relación hay entre las unidades vendidas y los ingresos por producto?',
  '¿Cómo se distribuyen los importes por línea de venta?',
]
