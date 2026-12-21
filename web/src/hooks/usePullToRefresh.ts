import { useEffect, useState } from 'react'

const PULL_THRESHOLD_PX = 72

interface PullToRefreshOptions {
  onRefresh: () => void | Promise<void>
  enabled?: boolean
}

export function usePullToRefresh({
  onRefresh,
  enabled = true,
}: PullToRefreshOptions): { pullDistance: number; refreshing: boolean } {
  const [pullDistance, setPullDistance] = useState(0)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    if (!enabled) return
    let startY: number | null = null
    let active = false

    function atTop() {
      return (
        window.scrollY <= 0 ||
        document.scrollingElement?.scrollTop === 0 ||
        document.documentElement.scrollTop === 0
      )
    }

    function handleTouchStart(event: TouchEvent) {
      if (event.touches.length !== 1 || !atTop()) return
      startY = event.touches[0].clientY
      active = true
    }

    function handleTouchMove(event: TouchEvent) {
      if (startY === null || !active) return
      const distance = event.touches[0].clientY - startY
      if (distance <= 0) {
        setPullDistance(0)
        return
      }
      if (!atTop()) {
        active = false
        setPullDistance(0)
        return
      }
      setPullDistance(Math.min(96, distance * 0.5))
    }

    async function finish() {
      const shouldRefresh = pullDistance >= PULL_THRESHOLD_PX
      startY = null
      active = false
      setPullDistance(0)
      if (!shouldRefresh || refreshing) return
      setRefreshing(true)
      try {
        await onRefresh()
      } finally {
        setRefreshing(false)
      }
    }

    window.addEventListener('touchstart', handleTouchStart, { passive: true })
    window.addEventListener('touchmove', handleTouchMove, { passive: true })
    window.addEventListener('touchend', finish)
    window.addEventListener('touchcancel', finish)
    return () => {
      window.removeEventListener('touchstart', handleTouchStart)
      window.removeEventListener('touchmove', handleTouchMove)
      window.removeEventListener('touchend', finish)
      window.removeEventListener('touchcancel', finish)
    }
  }, [enabled, onRefresh, pullDistance, refreshing])

  return { pullDistance, refreshing }
}
