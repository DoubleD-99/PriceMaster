import { useCallback, useEffect, useState } from 'react'

export function useElementWidth<T extends HTMLElement = HTMLDivElement>() {
  const [node, setNode] = useState<T | null>(null)
  const [width, setWidth] = useState<number>()

  const ref = useCallback((next: T | null) => setNode(next), [])

  useEffect(() => {
    if (node === null) return
    const update = () => setWidth(node.getBoundingClientRect().width)
    update()
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', update)
      return () => window.removeEventListener('resize', update)
    }
    const observer = new ResizeObserver(update)
    observer.observe(node)
    return () => observer.disconnect()
  }, [node])

  return [ref, width] as const
}
