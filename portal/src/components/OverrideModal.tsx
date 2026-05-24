import React, { useState } from 'react'
import { Entity } from '../api/client'

interface Props {
  entity: Entity
  uid: string
  onConfirm: (reason: string) => Promise<void>
  onClose: () => void
}

const MIN_REASON_LEN = 20

export function OverrideModal({ entity, uid, onConfirm, onClose }: Props) {
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isValid = reason.trim().length >= MIN_REASON_LEN

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!isValid) return
    setSubmitting(true)
    setError(null)
    try {
      await onConfirm(reason.trim())
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Override failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
      <div className="bg-gray-900 border border-gray-700 rounded-xl w-full max-w-md shadow-2xl">
        <div className="px-6 py-4 border-b border-gray-700">
          <h2 className="text-lg font-semibold text-white">Override Redaction</h2>
          <p className="text-sm text-gray-400 mt-1">
            Un-mask false positive: <code className="text-amber-400">{entity.entity_type}</code>
          </p>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="text-xs text-gray-500 font-mono bg-gray-800 rounded p-2">
            Span: [{entity.span_start}–{entity.span_end}] · Confidence: {(entity.confidence * 100).toFixed(0)}%
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Reason for override <span className="text-red-400">*</span>
            </label>
            <textarea
              value={reason}
              onChange={e => setReason(e.target.value)}
              rows={4}
              placeholder="Explain why this entity is a false positive (minimum 20 characters)..."
              className="w-full bg-gray-800 border border-gray-600 rounded-lg px-3 py-2 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-blue-500 resize-none"
            />
            <div className="flex justify-between mt-1">
              <span className={`text-xs ${reason.trim().length >= MIN_REASON_LEN ? 'text-green-400' : 'text-gray-500'}`}>
                {reason.trim().length}/{MIN_REASON_LEN} minimum characters
              </span>
            </div>
          </div>

          {error && (
            <div className="text-sm text-red-400 bg-red-900/30 rounded p-2">{error}</div>
          )}

          <div className="flex gap-3 justify-end pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!isValid || submitting}
              className="px-4 py-2 bg-amber-600 hover:bg-amber-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-medium rounded-lg transition-colors"
            >
              {submitting ? 'Submitting...' : 'Override Redaction'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
