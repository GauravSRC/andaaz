import { useEffect, useRef, useState, type FormEvent } from 'react'
import { flushSync } from 'react-dom'
import { ArrowLeft, Check, CircleHelp, Eye, Film, Mic, Play, Save } from 'lucide-react'
import { api, ApiError } from './api'
import { type Job, type Recipe, type Step, clock, quantity, techniqueHash, techniqueLabel, techniqueCredit } from './model'
import { ErrorBox, Loading, useApp } from './ui'
import { Actions } from './Actions'
import { Cook } from './Cook'

type Book = { recipe: Recipe; job?: Job; url: string }
type PlayClip = (index: number, spoken?: boolean) => void

export function Detail({ id, cooking }: { id?: string; cooking: boolean }) {
  const { go } = useApp()
  const [book, setBook] = useState<Book>()
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let ignore = false
    setError('')
    async function read() {
      if (!id) return { recipe: await api<Recipe>('/sample'), url: '/sample.mp4' }
      const path = '/jobs/' + id
      const [job, recipe, media] = await Promise.all([
        api<Job>(path), api<Recipe>(path + '/recipe'), api<{ url: string }>(path + '/media'),
      ])
      return { job, recipe, url: media.url }
    }
    read().then(data => { if (!ignore) setBook(data) })
      .catch(e => { if (!ignore) setError(e.message) })
    return () => { ignore = true }
  }, [id, refresh])

  if (book && cooking && book.recipe.steps.length) return <Cook {...book} />
  return <div className="page shell">
    <button className="back" onClick={() => go(id ? '/#library' : '/')}><ArrowLeft />{id ? 'My recipes' : 'Home'}</button>
    {error ? <ErrorBox message={error} retry={() => setRefresh(n => n + 1)} /> : !book ? <Loading /> :
      <Review book={book} setBook={setBook} />}
  </div>
}

function Review({ book, setBook }: { book: Book; setBook: (book: Book) => void }) {
  const { recipe, job, url } = book
  const { go } = useApp()
  const [active, setActive] = useState(0)
  const [observation, setObservation] = useState<string>()
  const [tab, setTab] = useState('Recipe')
  const [mediaError, setMediaError] = useState('')
  const player = useRef<HTMLVideoElement>(null)
  const endAt = useRef(0)
  const focus = useRef<HTMLDivElement>(null)
  const pending = recipe.clarifications.filter(q => !q.answer)
  const step = recipe.steps[active]
  const linked = new Set(recipe.steps.flatMap(s => s.evidence_ids))
  const unlinked = (recipe.events ?? []).filter(e => !linked.has(e.id) && !e.ambiguous && e.action !== 'unknown')
  const selected = unlinked.find(e => e.id === observation)

  function activate(next: string) {
    if (!matchMedia('(max-width:800px)').matches) return
    if (next !== 'Source') player.current?.pause()
    // Apply the tab and its focus together. A delayed focus can dismiss a newly opened menu.
    flushSync(() => setTab(next))
    focus.current?.scrollIntoView({ block: 'start' })
    focus.current?.focus({ preventScroll: true })
  }

  function seek(start: number, end: number | null) {
    const video = player.current!
    activate('Source')
    endAt.current = (end ?? start) > start ? end! : start + 1
    video.currentTime = start
    video.play().catch(e => {
      if (e.name !== 'AbortError') setMediaError('Couldn’t replay this clip. Refresh the video link or use the player controls.')
    })
  }

  const play: PlayClip = (index, spoken = false) => {
    const target = recipe.steps[index]
    const start = spoken ? target.narration_start : target.start
    const end = spoken ? target.narration_end : target.end
    if (start == null) return
    setActive(index)
    setObservation(undefined)
    seek(start, end)
  }
  const reload = async () => {
    try {
      const media = job ? await api<{ url: string }>('/jobs/' + job.id + '/media') : { url }
      setMediaError('')
      setBook({ ...book, url: media.url })
      player.current?.load()
    } catch (e) { setMediaError((e as Error).message) }
  }

  return <>
    <div className="recipe-head">
      <div>
        <p className="eyebrow">{!job ? 'Illustrated sample · Read only' :
          (recipe.metadata.illustrative ? 'Demo copy · ' : '') + 'Revision ' + recipe.version}</p>
        <h1>{job?.title ?? 'Masala chai'}</h1>
        <p>{recipe.steps.length} steps · {recipe.ingredients.length} ingredients · {clock(recipe.duration)} video</p>
      </div>
      <Actions job={job} recipe={recipe} update={next => setBook({ ...book, job: next })}
        remove={() => go('/#library')} />
    </div>
    <div className="tabs" aria-label="Recipe view">
      {['Recipe', 'Source', 'Review'].map((label, i) =>
        <button key={label} aria-pressed={tab === label} onClick={() => activate(label)}>
          {label}{i === 2 && pending.length ? ' (' + pending.length + ')' : ''}
        </button>)}
    </div>
    <div ref={focus} tabIndex={-1} className="review-layout" data-tab={tab}>
      <aside className="source panel">
        <div className="panel-head"><h2>Source video</h2><Film /></div>
        <video ref={player} controls playsInline preload="metadata" src={url}
          aria-label="Source video" onError={() => setMediaError('Video unavailable. Refresh the link to retry.')}
          onTimeUpdate={e => {
            if (endAt.current && e.currentTarget.currentTime >= endAt.current) {
              endAt.current = 0
              e.currentTarget.pause()
            }
          }} onPause={() => { endAt.current = 0 }} />
        {mediaError && <ErrorBox message={mediaError} retry={reload} />}
        {recipe.metadata.illustrative && <p className="small-text">Silent illustration. Speech times refer to a scripted Hindi transcript. No model inference.</p>}
        {!!step && <>
          <div className="timeline" aria-label="Action timeline">
            {recipe.steps.map((s, i) => <button key={s.id} aria-label={'Replay step ' + (i + 1)}
              aria-pressed={i === active} onClick={() => play(i, s.start == null)}>
              <span>{i + 1}</span>{clock(s.start ?? s.narration_start ?? 0)}
            </button>)}
          </div>
          <div className="quote">
            <span className="eyebrow">Step {active + 1} · Original words</span>
            <blockquote lang="hi">{step.quote}</blockquote>
            <Evidence step={step} play={play} index={active} />
            {recipe.alignments[active]?.rejection && <p className="small-text">{recipe.alignments[active].rejection}</p>}
          </div>
        </>}
        {!!unlinked.length && <section className="unlinked">
          <h3>Unlinked actions</h3>
          <p className="small-text">Compare these frame observations with the speech. They don’t verify a step.</p>
          <div className="evidence">{unlinked.map(e =>
            <button key={e.id} aria-pressed={observation === e.id}
              onClick={() => { setObservation(e.id); seek(e.start, e.end) }}>
              <Eye />Action {clock(e.start)}
            </button>)}</div>
          <p aria-live="polite">{selected && <>Vision suggested <strong>{selected.action} {selected.ingredient}</strong> · unverified</>}</p>
        </section>}
        {!recipe.metadata.illustrative && <p className="small-text">Action times point to sampled frames. Check the surrounding video for context.</p>}
        {recipe.metadata.source_hash === techniqueHash && <p className="small-text">{techniqueLabel}{' '}
          <a href="https://commons.wikimedia.org/wiki/File:Making_chai_in_Kumbakonam.ogv" target="_blank" rel="noreferrer">{techniqueCredit}</a></p>}
      </aside>
      <div className="recipe-column">
        <Corrections recipe={recipe} id={job?.id} play={play} save={next => setBook({ ...book, recipe: next })} />
        <section className="panel ingredients">
          <h2>Ingredients</h2>
          {recipe.ingredients.length ? <ul>{recipe.ingredients.map(item => <li key={item.id}>
            <span>{item.name}</span><span>{quantity(item)}
              <small>{item.quantity.provenance === 'unresolved' ? 'Needs input' : item.quantity.provenance}</small>
            </span>
          </li>)}</ul> : <p>No ingredients identified in this recording.</p>}
        </section>
        <section className="panel instructions">
          <h2>Method</h2>
          {recipe.steps.length ? <ol>{recipe.steps.map((s, i) => <li key={s.id} className="step">
            <span className="step-no">{i + 1}</span>
            <div>
              <h3>{s.instruction}</h3>
              {pending.some(q => q.step_id === s.id) && <small className="flag">Needs input</small>}
              {s.cue && <p>Stop condition · {s.cue}</p>}
              {s.observed_state && <p>Observed · {s.observed_state}</p>}
              {s.prohibitions?.map((note, j) => <p className="flag" key={j}>Avoid · {note}</p>)}
              {s.timer_seconds && <p>Timer · {clock(s.timer_seconds)}</p>}
              <Evidence step={s} play={play} index={i} />
              <blockquote lang="hi">{s.quote}</blockquote>
            </div>
          </li>)}</ol> : <p>No current instructions identified. Try a clip with clearer speech and visible actions.</p>}
        </section>
      </div>
    </div>
  </>
}

function Evidence({ step, play, index }: { step: Step; play: PlayClip; index: number }) {
  return <div className="evidence">
    {step.narration_start != null && <button onClick={() => play(index, true)}>
      <Mic />Speech {clock(step.narration_start)}</button>}
    {step.start != null ? <button onClick={() => play(index)}>
      <Eye />Action {clock(step.start)}</button> : <span>No visual match</span>}
  </div>
}

function Corrections({ recipe, id, play, save }: {
  recipe: Recipe; id?: string; play: PlayClip; save: (next: Recipe) => void
}) {
  const { notify } = useApp()
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = recipe.clarifications.filter(q => !q.answer)
  const updates = Object.fromEntries(recipe.clarifications
    .filter(q => answers[q.id]?.trim() && answers[q.id].trim() !== q.answer)
    .map(q => [q.id, answers[q.id].trim()]))

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!id || busy || !Object.keys(updates).length) return
    setBusy(true)
    setError('')
    try {
      const next = await api<Recipe>('/jobs/' + id + '/recipe', 'PUT', {
        version: recipe.version, answers: updates,
      })
      setAnswers({})
      save(next)
      notify('Saved revision ' + next.version)
    } catch (e) {
      setError(e instanceof ApiError && e.status === 409
        ? 'Another revision was saved first. Copy your answers, reload and review the changes.'
        : (e as Error).message)
    } finally { setBusy(false) }
  }
  return <form className="corrections panel" onSubmit={submit}>
    <div className="panel-head">
      <h2>{pending.length ? 'Needs input' : 'Review complete'}</h2>
      {pending.length ? <CircleHelp /> : <Check className="check" />}
    </div>
    {recipe.clarifications.map(q => {
      const index = recipe.steps.findIndex(s => s.id === q.step_id)
      return <div className="question" key={q.id}>
        <button type="button" className="link" onClick={() => play(index, recipe.steps[index].start == null)}>
          <Play />Step {index + 1}
        </button>
        <label>{q.question}
          {id && <input placeholder="Your answer" maxLength={160} disabled={busy}
            value={answers[q.id] ?? q.answer ?? ''}
            onChange={e => setAnswers({ ...answers, [q.id]: e.target.value })} />}
        </label>
      </div>
    })}
    {error && <ErrorBox message={error} />}
    {!id ? <p className="small-text">This sample is read-only. The original cook would confirm the missing detail.</p>
      : !!recipe.clarifications.length && <button type="submit" className="btn small"
        disabled={busy || !Object.keys(updates).length}><Save />{busy ? 'Saving…' : 'Save revision'}</button>}
  </form>
}
