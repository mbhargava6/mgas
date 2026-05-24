import React, { useEffect, useState } from 'react'
import { api, ReviewDetail, Entity } from '../api/client'
import { DocumentViewer } from './DocumentViewer'
import { ManualRedact } from './ManualRedact'
import { OverrideModal } from './OverrideModal'
import { RiskScoreBadge } from './RiskScoreBadge'
import { useSyncScroll } from '../hooks/useSyncScroll'

interface Props {
  uid: string
  reviewerId: string
  onBack: () => void
}

type SidePanel = 'none' | 'manual'

export function ReviewPanel({ uid, reviewerId, onBack }: Props) {
  const [detail, setDetail] = useState<ReviewDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedEntity, setSelectedEntity] = useState<Entity | null>(null)
  const [sidePanel, setSidePanel] = useState<SidePanel>('none')
  const [actionMsg, setActionMsg] = useState<string | null>(null)

  const { attachLeft, attachRight } = useSyncScroll()

  useEffect(() => {
    setLoading(true)
    api.getReviewDetail(uid)
      .then(d => { setDetail(d); setError(null) })
      .catch(err => setError(err.message))
      .finally(() => setLoading(false))
  }, [uid])

  const showAction = (msg: string) => {
    setActionMsg(msg)
    setTimeout(() => setActionMsg(null), 3000)
  }

  const handleApprove = async () => {
    try {
      await api.approve(uid)
      showAction('Document approved.')
      onBack()
    } catch (err) {
      showAction(`Error: ${err instanceof Error ? err.message : err}`)
    }
  }

  const handleSubmit = async () => {
    try {
      await api.submit(uid)
      showAction('Review submitted.')
      onBack()
    } catch (err) {
      showAction(`Error: ${err instanceof Error ? err.message : err}`)
    }
  }

  const handleOverride = async (reason: string) => {
    if (!selectedEntity) return
    await api.override(uid, reason, {
      start: selectedEntity.span_start,
      end: selectedEntity.span_end,
    })
    showAction('Override recorded.')
    setSelectedEntity(null)
  }

  if (loading) {
    return (
      <div className="flex-1 flex items-center justify-center text-gray-400">
        Loading document...
      </div>
    )
  }

  if (error || !detail) {
    return (
      <div className="flex-1 flex items-center justify-center text-red-400">
        {error ?? 'Failed to load document'}
      </div>
    )
  }

  const tier = detail.risk_assessment?.hitl_tier ?? '1'

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center gap-4 px-6 py-3 border-b border-gray-800 bg-gray-900 shrink-0">
        <button
          onClick={onBack}
          className="text-sm text-gray-400 hover:text-white transition-colors"
        >
          ← Queue
        </button>
        <div className="flex-1 min-w-0">
          <p className="font-mono text-sm text-gray-300 truncate">{detail.uid}</p>
          <p className="text-xs text-gray-500 truncate">{detail.original_filename}</p>
        </div>
        <RiskScoreBadge score={detail.risk_score} tier={tier} />
        <div className="flex gap-2">
          <button
            onClick={() => setSidePanel(sidePanel === 'manual' ? 'none' : 'manual')}
            className="px-3 py-1.5 text-xs bg-gray-700 hover:bg-gray-600 text-white rounded transition-colors"
          >
            Manual Redact
          </button>
          <button
            onClick={handleApprove}
            className="px-3 py-1.5 text-xs bg-green-700 hover:bg-green-600 text-white rounded transition-colors"
          >
            Approve
          </button>
          <button
            onClick={handleSubmit}
            className="px-3 py-1.5 text-xs bg-blue-700 hover:bg-blue-600 text-white rounded transition-colors"
          >
            Submit
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="px-6 py-2 bg-blue-900/40 text-blue-300 text-sm border-b border-blue-800">
          {actionMsg}
        </div>
      )}

      {/* Risk detail bar */}
      {detail.risk_assessment?.flagged_combinations?.length > 0 && (
        <div className="px-6 py-2 bg-amber-900/30 border-b border-amber-800/50 text-xs text-amber-300">
          <strong>Flagged combinations:</strong>{' '}
          {detail.risk_assessment.flagged_combinations.map((fc, i) => (
            <span key={i}>
              {fc.quasi_identifiers.join(' × ')} (~{fc.estimated_population.toLocaleString()} people)
              {i < detail.risk_assessment.flagged_combinations.length - 1 ? ' | ' : ''}
            </span>
          ))}
        </div>
      )}

      {/* Document panes */}
      <div className="flex flex-1 overflow-hidden">
        <div className="flex-1 border-r border-gray-800 overflow-hidden flex flex-col">
          <DocumentViewer
            text={detail.original_text}
            entities={detail.annotation_layer}
            label="Original (annotated)"
            scrollRef={attachLeft}
            onEntityClick={setSelectedEntity}
          />
        </div>
        <div className="flex-1 overflow-hidden flex flex-col">
          <DocumentViewer
            text={detail.redacted_text}
            entities={[]}
            label="Redacted"
            scrollRef={attachRight}
            showRedacted
          />
        </div>
        {sidePanel === 'manual' && (
          <div className="w-80 border-l border-gray-800 p-4 overflow-y-auto bg-gray-900">
            <h3 className="text-sm font-semibold text-white mb-3">Manual Redaction</h3>
            <ManualRedact
              uid={uid}
              onRedactionAdded={() => showAction('Manual redaction saved.')}
            />
          </div>
        )}
      </div>

      {/* Override modal */}
      {selectedEntity && (
        <OverrideModal
          entity={selectedEntity}
          uid={uid}
          onConfirm={handleOverride}
          onClose={() => setSelectedEntity(null)}
        />
      )}
    </div>
  )
}
