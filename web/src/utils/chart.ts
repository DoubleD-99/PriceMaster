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

export type AxisEdgeAnchor = 'start' | 'middle' | 'end'

export function isEdgeTick(index: number, visibleTicksCount: number): boolean {
  return index === 0 || (visibleTicksCount > 0 && index === visibleTicksCount - 1)
}

export function edgeTickAnchor(index: number, visibleTicksCount: number): AxisEdgeAnchor {
  if (index === 0) return 'start'
  if (visibleTicksCount > 0 && index === visibleTicksCount - 1) return 'end'
  return 'middle'
}

// Recharts сдвигает крайние подписи внутрь области графика, чтобы вписать их
// по центру. Для textAnchor start/end берём границу полосы: координата тика —
// это центр столбика, а payload.offset — половина ширины полосы.
export function edgeTickX(
  tickX: number | string,
  rawCoordinate: number | undefined,
  offset: number | undefined,
  index: number,
  visibleTicksCount: number,
): number {
  const coordinate = Number(rawCoordinate)
  const halfBand = Number(offset)
  if (!isEdgeTick(index, visibleTicksCount) || !Number.isFinite(coordinate)) return Number(tickX)
  if (!Number.isFinite(halfBand)) return coordinate
  return index === 0 ? coordinate - halfBand : coordinate + halfBand
}

let measureSpan: HTMLSpanElement | undefined

function measuredTextWidth(text: string, fontSize: number): number {
  const estimated = text.length * fontSize * 0.6
  if (typeof document === 'undefined') return estimated

  let span = measureSpan
  if (span === undefined) {
    span = document.createElement('span')
    Object.assign(span.style, {
      position: 'absolute',
      top: '-20000px',
      left: '0',
      padding: '0',
      margin: '0',
      border: 'none',
      whiteSpace: 'pre',
      fontFamily: 'sans-serif',
    })
    document.body.appendChild(span)
    measureSpan = span
  }

  span.style.fontSize = `${fontSize}px`
  span.textContent = text
  const width = span.getBoundingClientRect().width
  return width > 0 ? width : estimated
}

// День недели центрируется под датой. Для крайних подписей дата прижата к
// границе (textAnchor start/end), поэтому сдвигаем вторую строку на половину
// её ширины в сторону центра подписи.
export function centeredSubLabelX(anchor: AxisEdgeAnchor, text: string, fontSize: number): number {
  if (anchor === 'middle') return 0
  return (anchor === 'start' ? 1 : -1) * measuredTextWidth(text, fontSize) / 2
}

// Переносим по фактической ширине текста, а не по числу символов: узкие
// буквы и кириллица занимают разную ширину, поэтому символьный лимит либо
// обрезает влезающую подпись, либо оставляет вылезшую за ось.
export function splitChartLabel(label: string, maxWidth: number, fontSize: number): string[] {
  if (maxWidth <= 0) return [label]
  const fits = (text: string) => measuredTextWidth(text, fontSize) <= maxWidth
  const lines: string[] = []
  let current = ''

  for (const word of label.split(/\s+/).filter(Boolean)) {
    let part = ''
    for (const char of word) {
      const candidate = part + char
      if (part !== '' && !fits(candidate)) {
        lines.push(part)
        part = char
      } else {
        part = candidate
      }
    }
    if (part === '') continue
    const candidate = current === '' ? part : `${current} ${part}`
    if (current !== '' && !fits(candidate)) {
      lines.push(current)
      current = part
    } else {
      current = candidate
    }
  }
  if (current !== '') lines.push(current)
  return lines.length === 0 ? [label] : lines
}
