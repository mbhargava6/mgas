const BASE_URL = import.meta.env.VITE_VAULT_URL ?? 'http://localhost:8000'

export interface QueueItem {
  uid: string
  original_filename: string
  risk_score: number
  status: string
  created_at: string
}

export interface Entity {
  span_start: number
  span_end: number
  entity_type: string
  tag: string
  confidence: number
  source: string
  matched_text: string
}

export interface RiskAssessment {
  score: number
  hitl_tier: string
  geographic_specificity: string
  rare_icd_flags: string[]
  flagged_combinations: Array<{
    quasi_identifiers: string[]
    estimated_population: number
    entity_spans: Array<[number, number]>
  }>
}

export interface ReviewDetail {
  uid: string
  original_filename: string
  risk_score: number
  status: string
  created_at: string
  original_text: string
  redacted_text: string
  annotation_layer: Entity[]
  risk_assessment: RiskAssessment
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  extraHeaders: Record<string, string> = {}
): Promise<T> {
  const reviewerId = sessionStorage.getItem('reviewer_id') ?? 'anonymous'
  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Reviewer-ID': reviewerId,
      ...extraHeaders,
      ...(options.headers ?? {}),
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status} ${res.statusText}: ${text}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  getQueue: () => request<QueueItem[]>('/review/queue'),

  getReviewDetail: (uid: string) => request<ReviewDetail>(`/review/${uid}`),

  approve: (uid: string) =>
    request<{ uid: string; status: string }>(`/review/${uid}/approve`, { method: 'POST' }),

  override: (uid: string, reason: string, entitySpan?: { start: number; end: number }) =>
    request<{ uid: string; override_recorded: boolean }>(`/review/${uid}/override`, {
      method: 'POST',
      body: JSON.stringify({ reason, entity_span: entitySpan }),
    }),

  manualRedact: (
    uid: string,
    spanStart: number,
    spanEnd: number,
    entityType: string,
    boundingBox?: { x: number; y: number; width: number; height: number }
  ) =>
    request<{ uid: string; redaction_recorded: boolean }>(`/review/${uid}/manual-redact`, {
      method: 'POST',
      body: JSON.stringify({
        span_start: spanStart,
        span_end: spanEnd,
        entity_type: entityType,
        bounding_box: boundingBox,
      }),
    }),

  submit: (uid: string) =>
    request<{ uid: string; status: string }>(`/review/${uid}/submit`, { method: 'POST' }),

  ingest: (file: File, uploaderId: string) => {
    const formData = new FormData()
    formData.append('file', file)
    return fetch(`${BASE_URL}/ingest`, {
      method: 'POST',
      headers: { 'X-Uploader-ID': uploaderId },
      body: formData,
    }).then(res => res.json())
  },
}
