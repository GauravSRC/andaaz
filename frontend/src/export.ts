import { clock, quantity, techniqueHash, techniqueCredit, techniqueLabel, type Recipe } from './model'

// Keep generated Markdown plain even when titles and answers contain HTML or links.
function literal(value: string) {
  return value.replace(/\s+/g, ' ').replace(/[!#*+\-.[\]_~|\\`]/g, '\\$&')
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
}

export function markdown(title: string, recipe: Recipe) {
  return [
    '# ' + literal(title),
    ...(recipe.metadata.source_hash === techniqueHash ? [techniqueLabel, techniqueCredit,
      'https://commons.wikimedia.org/wiki/File:Making_chai_in_Kumbakonam.ogv',
      'https://creativecommons.org/licenses/by/2.0/'] : []),
    (recipe.metadata.illustrative ? 'Illustrated sample · ' : '') + 'Revision ' + recipe.version,
    '## Ingredients',
    ...recipe.ingredients.map(i => '- ' + literal(i.name) + ' — ' + literal(quantity(i)) +
      ' (' + i.quantity.provenance + ')'),
    '## Method',
    ...recipe.steps.flatMap((step, index) => [
      '### ' + (index + 1) + '. ' + literal(step.instruction),
      ...(step.cue ? ['Stop condition · ' + literal(step.cue)] : []),
      ...(step.observed_state ? ['Observed · ' + literal(step.observed_state)] : []),
      ...(step.prohibitions ?? []).map(note => 'Avoid · ' + literal(note)),
      ...(step.timer_seconds ? ['Timer · ' + clock(step.timer_seconds)] : []),
      'Speech ' + clock(step.narration_start!) + ' · ' +
        (step.start == null ? 'No visual match' : 'Action ' + clock(step.start)),
      '> ' + literal(step.quote || ''),
      ...recipe.clarifications.filter(q => q.step_id === step.id)
        .map(q => literal(q.question) + ' — ' + (q.answer ? literal(q.answer) : 'Unconfirmed')),
    ]),
  ].join('\n\n')
}

export function download(title: string, recipe: Recipe, kind: 'json' | 'md') {
  const raw = kind === 'json' ? JSON.stringify({ title, ...recipe }, null, 2) : markdown(title, recipe)
  const blob = new Blob([raw], { type: kind === 'json' ? 'application/json' : 'text/markdown;charset=utf-8' })
  const link = document.createElement('a')
  link.download = 'andaaz-v' + recipe.version + '.' + kind
  link.href = URL.createObjectURL(blob)
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}
