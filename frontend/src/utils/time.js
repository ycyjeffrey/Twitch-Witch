const TAIPEI_DATE_TIME_FORMATTER = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Taipei',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

function extractParts(iso) {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return Object.fromEntries(
    TAIPEI_DATE_TIME_FORMATTER.formatToParts(date).map(({ type, value }) => [type, value]),
  )
}

export function formatUtc8DateTime(iso) {
  const parts = extractParts(iso)
  if (!parts) return ''
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute} UTC+8`
}

export function formatUtc8Short(iso) {
  const parts = extractParts(iso)
  if (!parts) return ''
  return `${parts.month}-${parts.day} ${parts.hour}:${parts.minute} UTC+8`
}

export function formatUtc8Date(iso, fallback = '') {
  const parts = extractParts(iso)
  if (!parts) return fallback
  return `${parts.year}-${parts.month}-${parts.day}`
}
