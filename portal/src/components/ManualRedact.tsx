import React, { useRef, useState, useCallback } from 'react'
import { api } from '../api/client'

interface Props {
  uid: string
  onRedactionAdded: () => void
}

interface Rect {
  x: number
  y: number
  width: number
  height: number
}

const ENTITY_TYPES = [
  'PERSON', 'DATE', 'PHONE', 'EMAIL', 'MRN', 'OHIP', 'HEALTH_CARD',
  'SSN', 'SIN', 'LOCATION', 'ORGANIZATION', 'DEVICE_ID', 'OTHER',
]

export function ManualRedact({ uid, onRedactionAdded }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [drawing, setDrawing] = useState(false)
  const [startPos, setStartPos] = useState({ x: 0, y: 0 })
  const [currentRect, setCurrentRect] = useState<Rect | null>(null)
  const [pendingRect, setPendingRect] = useState<Rect | null>(null)
  const [entityType, setEntityType] = useState('PERSON')
  const [spanStart, setSpanStart] = useState(0)
  const [spanEnd, setSpanEnd] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const handleMouseDown = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = canvasRef.current!.getBoundingClientRect()
    setStartPos({ x: e.clientX - rect.left, y: e.clientY - rect.top })
    setDrawing(true)
    setPendingRect(null)
  }, [])

  const handleMouseMove = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!drawing || !canvasRef.current) return
    const rect = canvasRef.current.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    const newRect: Rect = {
      x: Math.min(startPos.x, x),
      y: Math.min(startPos.y, y),
      width: Math.abs(x - startPos.x),
      height: Math.abs(y - startPos.y),
    }
    setCurrentRect(newRect)

    const ctx = canvasRef.current.getContext('2d')!
    ctx.clearRect(0, 0, canvasRef.current.width, canvasRef.current.height)
    ctx.fillStyle = 'rgba(239, 68, 68, 0.2)'
    ctx.strokeStyle = '#EF4444'
    ctx.lineWidth = 2
    ctx.fillRect(newRect.x, newRect.y, newRect.width, newRect.height)
    ctx.strokeRect(newRect.x, newRect.y, newRect.width, newRect.height)
  }, [drawing, startPos])

  const handleMouseUp = useCallback(() => {
    setDrawing(false)
    if (currentRect && currentRect.width > 5 && currentRect.height > 5) {
      setPendingRect(currentRect)
    }
    setCurrentRect(null)
  }, [currentRect])

  const handleSubmit = async () => {
    setSubmitting(true)
    try {
      await api.manualRedact(uid, spanStart, spanEnd, entityType, pendingRect ?? undefined)
      setMessage('Redaction recorded.')
      setPendingRect(null)
      const ctx = canvasRef.current?.getContext('2d')
      ctx?.clearRect(0, 0, canvasRef.current!.width, canvasRef.current!.height)
      onRedactionAdded()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-400">
        Draw a rectangle over text to mark it for manual redaction.
      </p>
      <canvas
        ref={canvasRef}
        width={600}
        height={400}
        className="border border-gray-700 rounded w-full cursor-crosshair bg-gray-900"
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
      />
      {pendingRect && (
        <div className="space-y-2">
          <div className="flex gap-2">
            <select
              value={entityType}
              onChange={e => setEntityType(e.target.value)}
              className="flex-1 bg-gray-800 border border-gray-600 rounded px-2 py-1 text-sm text-white"
            >
              {ENTITY_TYPES.map(t => <option key={t}>{t}</option>)}
            </select>
          </div>
          <div className="flex gap-2">
            <input
              type="number"
              value={spanStart}
              onChange={e => setSpanStart(Number(e.target.value))}
              placeholder="Span start"
              className="flex-1 bg-gray-800 border border-gray-600 rounded px-2 py-1 text-sm text-white"
            />
            <input
              type="number"
              value={spanEnd}
              onChange={e => setSpanEnd(Number(e.target.value))}
              placeholder="Span end"
              className="flex-1 bg-gray-800 border border-gray-600 rounded px-2 py-1 text-sm text-white"
            />
          </div>
          <button
            onClick={handleSubmit}
            disabled={submitting}
            className="w-full py-1.5 bg-red-700 hover:bg-red-600 disabled:opacity-50 text-white text-sm rounded transition-colors"
          >
            {submitting ? 'Submitting...' : 'Confirm Manual Redaction'}
          </button>
        </div>
      )}
      {message && <p className="text-xs text-green-400">{message}</p>}
    </div>
  )
}
