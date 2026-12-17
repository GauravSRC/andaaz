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
  observed_state?: string | null
  prohibitions?: string[]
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
  events?: { id: string; action: string; ingredient: string | null; state: string | null;
    start: number; end: number; ambiguous: boolean }[]
  alignments: { rejection: string | null }[]
  metadata: { illustrative?: boolean; source_hash?: string }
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
      provenance: 'spoken' | 'visible-text' | 'cook-confirmed' | 'reviewer-provided' | 'unresolved'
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

// Applies only to this exact face-cropped CC BY derivative. Never sent to a model.
export const techniqueHash = '405892cef3ee54cfa962eaeecf0b4837b3e1991a06bbc5943b9fc8322f476a9c'
export const techniqueLabel = 'Licensed cooking footage with added synthetic Hindi narration — demonstration fixture.'
export const techniqueCredit = 'Making chai in Kumbakonam by Arian Zwegers · CC BY 2.0 · cropped, slowed and dubbed'

export const clock = (s: number) =>
  Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')

export function quantity({ quantity: q }: Recipe['ingredients'][number]) {
  if (q.wording) return q.wording
  return q.value == null ? 'Unspecified' : [q.value, q.unit].filter(v => v != null).join(' ')
}

export function allowedPath(path: string) {
  return /^\/(?:upload|sample(?:\/cook)?|job\/[\w-]+|recipe\/[\w-]+(?:\/cook)?)?$/.test(path)
}
