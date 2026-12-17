export interface Job {
  id: string
  title: string
  language: 'hi' | 'hinglish'
  status: 'uploading' | 'queued' | 'validate' | 'transcribe' | 'frames' | 'speech' |
    'vision' | 'match' | 'ready' | 'failed' | 'cancelled' | 'deleting'
  created: string
  favorite: boolean
  error: string | null
  version: number
}

export interface Step {
  id: string
  instruction: string
  cue: string | null
  start: number | null
  end: number | null
  quote: string | null
  narration_start: number | null
  narration_end: number | null
  timer_seconds: number | null
  ingredient_ids: string[]
  evidence_ids: string[]
}

export interface Recipe {
  source_id: string
  alignments: { rejection: string | null }[]
  metadata: { illustrative?: boolean }
  version: number
  duration: number
  steps: Step[]
  ingredients: {
    id: string
    name: string
    quantity: {
      wording: string
      value: number | null
      unit: string | null
      provenance: 'spoken' | 'visible-text' | 'cook-confirmed' | 'unresolved'
      evidence_ids: string[]
    }
  }[]
  clarifications: {
    id: string
    step_id: string
    question: string
    answer: string | null
  }[]
}

export const stage = {
  uploading: 'Waiting for upload', queued: 'Queued', validate: 'Checking video',
  transcribe: 'Transcribing speech', frames: 'Selecting frames',
  speech: 'Reading instructions', vision: 'Identifying visible actions',
  match: 'Matching words to actions', ready: 'Ready', failed: 'Processing failed',
  cancelled: 'Cancelled', deleting: 'Deletion pending',
}

export const clock = (s: number) =>
  Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')

export function quantity({ quantity: q }: Recipe['ingredients'][number]) {
  if (q.wording) return q.wording
  return q.value == null ? 'Unspecified' : [q.value, q.unit].filter(v => v != null).join(' ')
}

export function allowedPath(path: string) {
  return /^\/(?:upload|sample(?:\/cook)?|job\/[\w-]+|recipe\/[\w-]+(?:\/cook)?)?$/.test(path)
}
