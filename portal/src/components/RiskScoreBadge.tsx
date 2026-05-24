import React from 'react'

interface Props {
  score: number
  tier?: string
  showTier?: boolean
}

function getRiskColor(score: number): string {
  if (score >= 50) return 'bg-red-600 text-white'
  if (score >= 5) return 'bg-amber-500 text-white'
  return 'bg-green-600 text-white'
}

function getRiskLabel(score: number): string {
  if (score >= 75) return 'Critical'
  if (score >= 50) return 'High'
  if (score >= 20) return 'Medium'
  if (score >= 5) return 'Low'
  return 'Minimal'
}

export function RiskScoreBadge({ score, tier, showTier = true }: Props) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${getRiskColor(score)}`}
        title={`Risk score: ${score}/100`}
      >
        {score} — {getRiskLabel(score)}
      </span>
      {showTier && tier && (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-gray-700 text-gray-200">
          Tier {tier}
        </span>
      )}
    </div>
  )
}
