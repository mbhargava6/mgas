import React from 'react'
import { Entity } from '../api/client'
import { AnnotationLayer } from './AnnotationLayer'

interface Props {
  text: string
  entities: Entity[]
  label: string
  scrollRef: (el: HTMLDivElement | null) => void
  onEntityClick?: (entity: Entity) => void
  showRedacted?: boolean
}

export function DocumentViewer({ text, entities, label, scrollRef, onEntityClick, showRedacted }: Props) {
  return (
    <div className="flex flex-col h-full">
      <div className="px-4 py-2 bg-gray-800 border-b border-gray-700 flex items-center gap-2">
        <span className="text-xs font-semibold text-gray-400 uppercase tracking-wider">{label}</span>
        {showRedacted && (
          <span className="text-xs text-gray-500">([TAG_nnn] = redacted identifier)</span>
        )}
      </div>
      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto"
      >
        {showRedacted ? (
          <pre className="whitespace-pre-wrap font-mono text-sm text-gray-200 leading-relaxed p-4">
            {text.replace(/\[([A-Z_]+_\d+)\]/g, (match) => match)}
          </pre>
        ) : (
          <AnnotationLayer
            text={text}
            entities={entities}
            onEntityClick={onEntityClick}
          />
        )}
      </div>
    </div>
  )
}
