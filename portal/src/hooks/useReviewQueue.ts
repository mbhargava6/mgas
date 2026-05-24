import { useState, useEffect, useCallback } from 'react'
import { api, QueueItem } from '../api/client'

export function useReviewQueue(pollIntervalMs = 30_000) {
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchQueue = useCallback(async () => {
    try {
      const items = await api.getQueue()
      setQueue(items)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load queue')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchQueue()
    const interval = setInterval(fetchQueue, pollIntervalMs)
    return () => clearInterval(interval)
  }, [fetchQueue, pollIntervalMs])

  return { queue, loading, error, refresh: fetchQueue }
}
