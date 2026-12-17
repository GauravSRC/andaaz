import { expect, test } from 'vitest'
import { markdown } from './export'
import { type Recipe, allowedPath, clock } from './model'

test('login returns only to recipe routes in this origin', () => {
  expect(allowedPath('/recipe/abc123/cook')).toBe(true)
  for (const path of ['//evil.test', 'https://elsewhere', '/recipe/../upload', '/callback', '/sample?url=x']) {
    expect(allowedPath(path)).toBe(false)
  }
})

test('Markdown preserves separate speech/action times and avoids adding timers', () => {
  const data: Recipe = {
    source_id: 'test', metadata: {}, duration: 80, version: 1,
    steps: [{
      id: 's1', instruction: 'Add ginger.', quote: 'थोड़ा सा', start: 63, end: 64,
      narration_start: 58, narration_end: 60, cue: 'जब तक रंग गहरा हो जाए', timer_seconds: null,
      observed_state: 'Pale', prohibitions: ['चीनी नहीं डालें'],
      ingredient_ids: ['ginger'], evidence_ids: ['u1', 'e1'],
    }],
    ingredients: [{ id: 'ginger', name: 'ginger', quantity: {
      wording: 'थोड़ा सा', provenance: 'unresolved', evidence_ids: ['u1'], value: null, unit: null,
    } }],
    clarifications: [{ id: 'q1', step_id: 's1', question: 'How much?', answer: null }],
    alignments: [{ rejection: null }],
  }
  const text = markdown('<img src="x">\n# [fake](url)', data)
  expect(text).toContain('थोड़ा सा (unresolved)')
  expect(text).toContain('How much? — Unconfirmed')
  expect(text).toContain('Speech 0:58 · Action 1:03')
  expect(text).toContain('Stop condition · जब तक रंग गहरा हो जाए')
  expect(text).toContain('Observed · Pale')
  expect(text).toContain('Avoid · चीनी नहीं डालें')
  expect(text).not.toMatch(/<img|\[fake\]|Timer/)
  data.steps[0].timer_seconds = 65
  expect(markdown('Chai', data)).toContain('Timer · 1:05')
  expect(clock(.9)).toBe('0:00')
})
