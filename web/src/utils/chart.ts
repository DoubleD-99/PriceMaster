const WEEKDAYS = ['ВС', 'ПН', 'ВТ', 'СР', 'ЧТ', 'ПТ', 'СБ'] as const

export function weekdayShort(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (match === null) return ''
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  if (Number.isNaN(date.getTime())) return ''
  return WEEKDAYS[date.getDay()]
}

export function dayLabel(value: string): string {
  return `${value.slice(8, 10)}.${value.slice(5, 7)}`
}

export function dayTickInterval(length: number, width?: number): number {
  let interval = 0
  if (length > 120) interval = Math.ceil(length / 24) - 1
  else if (length > 60) interval = 2
  else if (length > 30) interval = 1

  if (width === undefined || width <= 0) return interval

  const minTickSpacing = 58
  const maxTicks = Math.max(2, Math.floor(width / minTickSpacing))
  const widthInterval = Math.max(0, Math.ceil(length / maxTicks) - 1)
  return Math.max(interval, widthInterval)
}

export function chartTickFontSize(width?: number): number {
  if (width === undefined) return 12
  if (width < 360) return 9
  if (width < 480) return 10
  if (width < 720) return 11
  return 12
}

export function axisLabelWidth(width?: number): number {
  if (width === undefined) return 90
  if (width < 360) return 64
  if (width < 480) return 74
  return 90
}

export function axisLabelMaxChars(width?: number): number {
  if (width === undefined) return 13
  if (width < 360) return 8
  if (width < 480) return 10
  return 13
}

export function splitChartLabel(label: string, maxChars: number): string[] {
  const lines: string[] = []
  let current = ''
  const pushCurrent = () => {
    if (current !== '') {
      lines.push(current)
      current = ''
    }
  }

  for (const word of label.split(/\s+/).filter(Boolean)) {
    let part = word
    while (part.length > maxChars) {
      pushCurrent()
      lines.push(part.slice(0, maxChars))
      part = part.slice(maxChars)
    }
    if (part === '') continue
    const candidate = current === '' ? part : `${current} ${part}`
    if (candidate.length <= maxChars) {
      current = candidate
    } else {
      pushCurrent()
      current = part
    }
  }
  pushCurrent()
  return lines.length === 0 ? [label] : lines
}
