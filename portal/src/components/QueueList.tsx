import React from 'react'
import { QueueItem } from '../api/client'
import { RiskScoreBadge } from './RiskScoreBadge'
import { useReviewQueue } from '../hooks/useReviewQueue'

interface Props {
  onSelectDocument: (uid: string) => void
}

function timeInQueue(createdAt: string): string {
  const created = new Date(createdAt)
  const now = new Date()
  const diffMs = now.getTime() - created.getTime()
  const diffMins = Math.floor(diffMs / 60_000)
  if (diffMins < 60) return `${diffMins}m ago`
  const diffHours = Math.floor(diffMins / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  return `${Math.floor(diffHours / 24)}d ago`
}

function statusBadge(status: string) {
  const colors: Record<string, string> = {
    pending_review: 'bg-blue-600',
    in_review: 'bg-yellow-600',
    approved: 'bg-green-600',
    complete: 'bg-gray-600',
    failed: 'bg-red-700',
  }
  return (
    <span className={`px-2 py-0.5 rounded text-xs font-medium text-white ${colors[status] ?? 'bg-gray-500'}`}>
      {status.replace('_', ' ')}
    </span>
  )
}

export function QueueList({ onSelectDocument }: Props) {
  const { queue, loading, error, refresh } = useReviewQueue()

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between px-6 py-4 border-b border-gray-800">
        <h1 className="text-xl font-bold text-white">MGAS Review Queue</h1>
        <button
          onClick={refresh}
          className="text-sm text-gray-400 hover:text-white transition-colors"
        >
          Refresh
        </button>
      </div>

      {loading && (
        <div className="flex-1 flex items-center justify-center text-gray-400">
          Loading queue...
        </div>
      )}

      {error && (
        <div className="m-4 p-3 bg-red-900/50 border border-red-700 rounded text-red-300 text-sm">
          {error}
        </div>
      )}

      {!loading && !error && queue.length === 0 && (
        <div className="flex-1 flex items-center justify-center text-gray-500">
          No documents pending review
        </div>
      )}

      <div className="flex-1 overflow-y-auto divide-y divide-gray-800">
        {queue.map((item) => (
          <button
            key={item.uid}
            onClick={() => onSelectDocument(item.uid)}
            className="w-full text-left px-6 py-4 hover:bg-gray-800 transition-colors group"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-mono text-gray-300 truncate group-hover:text-white">
                  {item.uid}
                </p>
                <p className="text-xs text-gray-500 truncate mt-0.5">
                  {item.original_filename}
                </p>
              </div>
              <div className="flex flex-col items-end gap-1 shrink-0">
                <RiskScoreBadge score={item.risk_score} showTier={false} />
                {statusBadge(item.status)}
                <span className="text-xs text-gray-600">{timeInQueue(item.created_at)}</span>
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}
