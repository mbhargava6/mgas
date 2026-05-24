import React, { useMemo } from 'react'
import { Entity } from '../api/client'

interface Props {
  text: string
  entities: Entity[]
  onEntityClick?: (entity: Entity) => void
}

function getEntityColor(entityType: string): { bg: string; border: string } {
  // High-confidence PHI: red
  const highRisk = ['PERSON', 'PERSON_CANDIDATE', 'SSN', 'SIN', 'MRN', 'OHIP', 'HEALTH_CARD_ON',
    'HEALTH_CARD_BC', 'HEALTH_CARD_AB', 'HEALTH_CARD_QC', 'EMAIL', 'PHONE']
  // Medium: amber
  const medRisk = ['DATE', 'AGE', 'POSTAL_CODE_CA', 'ZIP_CODE_US', 'STREET_ADDRESS',
    'IP_ADDRESS', 'URL', 'LOCATION', 'ORGANIZATION']
  // Low / contextual: grey
  const et = entityType.replace('_RARE_SPECIALTY', '').replace('_CANDIDATE', '')
  if (highRisk.some(t => et.startsWith(t))) return { bg: '#EF444422', border: '#EF4444' }
  if (medRisk.some(t => et.startsWith(t))) return { bg: '#F59E0B22', border: '#F59E0B' }
  return { bg: '#6B728022', border: '#6B7280' }
}

export function AnnotationLayer({ text, entities, onEntityClick }: Props) {
  const segments = useMemo(() => {
    if (!entities.length) return [{ text, entity: null }]

    // Sort and deduplicate
    const sorted = [...entities].sort((a, b) => a.span_start - b.span_start)
    const parts: Array<{ text: string; entity: Entity | null }> = []
    let cursor = 0

    for (const ent of sorted) {
      if (ent.span_start > cursor) {
        parts.push({ text: text.slice(cursor, ent.span_start), entity: null })
      }
      if (ent.span_end > cursor) {
        parts.push({ text: text.slice(ent.span_start, ent.span_end), entity: ent })
        cursor = ent.span_end
      }
    }
    if (cursor < text.length) {
      parts.push({ text: text.slice(cursor), entity: null })
    }
    return parts
  }, [text, entities])

  return (
    <pre className="whitespace-pre-wrap font-mono text-sm text-gray-200 leading-relaxed p-4">
      {segments.map((seg, i) => {
        if (!seg.entity) {
          return <span key={i}>{seg.text}</span>
        }
        const { bg, border } = getEntityColor(seg.entity.entity_type)
        return (
          <span
            key={i}
            title={`${seg.entity.entity_type} (${(seg.entity.confidence * 100).toFixed(0)}% conf)`}
            onClick={() => onEntityClick?.(seg.entity!)}
            style={{
              backgroundColor: bg,
              borderBottom: `2px solid ${border}`,
              cursor: onEntityClick ? 'pointer' : 'default',
              borderRadius: '2px',
              padding: '0 1px',
            }}
          >
            {seg.text}
          </span>
        )
      })}
    </pre>
  )
}
