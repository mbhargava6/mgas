import React, { useState } from 'react'
import { QueueList } from './components/QueueList'
import { ReviewPanel } from './components/ReviewPanel'

type View = { type: 'queue' } | { type: 'review'; uid: string }

function getReviewerId(): string {
  let id = sessionStorage.getItem('reviewer_id')
  if (!id) {
    id = prompt('Enter your Reviewer ID:') ?? 'anonymous'
    sessionStorage.setItem('reviewer_id', id)
  }
  return id
}

export default function App() {
  const [view, setView] = useState<View>({ type: 'queue' })
  const reviewerId = getReviewerId()

  return (
    <div className="h-screen flex flex-col bg-gray-950">
      {view.type === 'queue' ? (
        <div className="flex-1 max-w-4xl mx-auto w-full">
          <QueueList onSelectDocument={(uid) => setView({ type: 'review', uid })} />
        </div>
      ) : (
        <ReviewPanel
          uid={view.uid}
          reviewerId={reviewerId}
          onBack={() => setView({ type: 'queue' })}
        />
      )}
    </div>
  )
}
