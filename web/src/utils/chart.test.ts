import { describe, expect, it } from 'vitest'

import { centeredSubLabelX, edgeTickAnchor, edgeTickX, splitChartLabel } from './chart'

describe('edgeTickX', () => {
  it('ставит крайние подписи на границы полос, а не в их центры', () => {
    expect(edgeTickX(70, 69.73333333333333, 13.733333333333333, 0, 6)).toBeCloseTo(56)
    expect(edgeTickX(866.2666666666667, 866.2666666666667, 13.733333333333333, 5, 6)).toBeCloseTo(880)
  })

  it('оставляет координату Recharts для остальных тиков', () => {
    expect(edgeTickX(300, 300, 13.7, 2, 6)).toBe(300)
  })

  it('откатывается к координате тика без offset', () => {
    expect(edgeTickX(70, 56, undefined, 0, 6)).toBe(56)
    expect(edgeTickX(70, undefined, 13.7, 0, 6)).toBe(70)
  })
})

describe('edgeTickAnchor', () => {
  it('выравнивает крайние подписи наружу', () => {
    expect(edgeTickAnchor(0, 6)).toBe('start')
    expect(edgeTickAnchor(5, 6)).toBe('end')
    expect(edgeTickAnchor(2, 6)).toBe('middle')
  })
})

describe('centeredSubLabelX', () => {
  it('оставляет день по центру для обычных подписей', () => {
    expect(centeredSubLabelX('middle', '17.12', 12)).toBe(0)
  })

  it('смещает день к центру крайней подписи', () => {
    const first = centeredSubLabelX('start', '17.12', 12)
    const last = centeredSubLabelX('end', '17.12', 12)
    expect(first).toBeGreaterThan(0)
    expect(last).toBeLessThan(0)
    expect(first).toBeCloseTo(-last)
  })
})

describe('splitChartLabel', () => {
  it('не переносит подпись, которая влезает в ось', () => {
    expect(splitChartLabel('Хлеб', 60, 10)).toEqual(['Хлеб'])
  })

  it('переносит по словам, когда подпись не влезает', () => {
    expect(splitChartLabel('Молоко 3.2%', 60, 10)).toEqual(['Молоко', '3.2%'])
  })

  it('разбивает длинное слово по факту ширины', () => {
    const lines = splitChartLabel('Администратор', 60, 10)
    expect(lines.length).toBeGreaterThan(1)
    expect(lines.join('')).toBe('Администратор')
    for (const line of lines) expect(line.length * 10 * 0.6).toBeLessThanOrEqual(60)
  })
})
