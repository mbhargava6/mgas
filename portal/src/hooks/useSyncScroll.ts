import { useRef, useCallback } from 'react'

/**
 * Synchronises scrollTop between two scrollable panes.
 * Returns ref callbacks to attach to each pane's container div.
 */
export function useSyncScroll() {
  const leftRef = useRef<HTMLDivElement | null>(null)
  const rightRef = useRef<HTMLDivElement | null>(null)
  const isSyncing = useRef(false)

  const handleLeftScroll = useCallback(() => {
    if (isSyncing.current || !rightRef.current || !leftRef.current) return
    isSyncing.current = true
    rightRef.current.scrollTop = leftRef.current.scrollTop
    requestAnimationFrame(() => { isSyncing.current = false })
  }, [])

  const handleRightScroll = useCallback(() => {
    if (isSyncing.current || !leftRef.current || !rightRef.current) return
    isSyncing.current = true
    leftRef.current.scrollTop = rightRef.current.scrollTop
    requestAnimationFrame(() => { isSyncing.current = false })
  }, [])

  const attachLeft = useCallback((el: HTMLDivElement | null) => {
    if (leftRef.current) {
      leftRef.current.removeEventListener('scroll', handleLeftScroll)
    }
    leftRef.current = el
    if (el) {
      el.addEventListener('scroll', handleLeftScroll, { passive: true })
    }
  }, [handleLeftScroll])

  const attachRight = useCallback((el: HTMLDivElement | null) => {
    if (rightRef.current) {
      rightRef.current.removeEventListener('scroll', handleRightScroll)
    }
    rightRef.current = el
    if (el) {
      el.addEventListener('scroll', handleRightScroll, { passive: true })
    }
  }, [handleRightScroll])

  return { attachLeft, attachRight }
}
