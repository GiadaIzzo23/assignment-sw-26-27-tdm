export const lap = (ms?: number | null) => {
  if (ms == null) return '–'
  const m = Math.floor(ms / 60000)
  const s = ((ms % 60000) / 1000).toFixed(3)
  return m ? `${m}:${s.padStart(6, '0')}` : s
}
export const km = (v?: number | null) => (v == null ? '–' : `${Number(v).toFixed(2)} km`)
export const num = (v?: number | null, unit = '', digits = 1) =>
  v == null ? '–' : `${Number(v).toFixed(digits)}${unit ? ` ${unit}` : ''}`
export const day = (iso?: string) => (iso ? new Date(iso).toLocaleDateString('en-GB') : '–')
export const clock = (iso?: string) =>
  iso ? new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '–'
