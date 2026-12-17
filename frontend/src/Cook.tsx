import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, CircleCheck, Play, RotateCcw, Timer } from 'lucide-react'
import { api } from './api'
import { clock, quantity, type Job, type Recipe } from './model'
import { ErrorBox, ThemeToggle, useApp } from './ui'

type Countdown = { step: number; end: number }

export function Cook({ recipe, job, url }: { recipe: Recipe; job?: Job; url: string }) {
  const { go } = useApp()
  const [index, setIndex] = useState(0)
  const [complete, setComplete] = useState(false)
  const [checked, setChecked] = useState<string[]>([])
  const [media, setMedia] = useState(url)
  const [error, setError] = useState('')
  const [timer, setTimer] = useState<Countdown>()
  const [now, setNow] = useState(Date.now)
  const end = useRef(0)
  const video = useRef<HTMLVideoElement>(null)
  const step = recipe.steps[index]
  const unresolved = recipe.clarifications.filter(c => c.step_id === step.id && !c.answer)
  const remaining = timer && Math.max(0, Math.ceil((timer.end - now) / 1000))
  const exit = () => go(job ? '/recipe/' + job.id : '/sample')

  useEffect(() => {
    if (timer == null || remaining === 0) return
    const tick = setInterval(() => setNow(Date.now()), 300)
    return () => clearInterval(tick)
  }, [timer, remaining === 0])

  const replay = async () => {
    const player = video.current!
    try {
      if (error) {
        if (job) {
          const fresh = await api<{ url: string }>('/jobs/' + job.id + '/media')
          setMedia(fresh.url)
          player.src = fresh.url
        }
        player.load()
      }
      setError('')
      const start = step.start ?? step.narration_start ?? 0
      end.current = Math.max(start + .5, (step.start == null ? step.narration_end : step.end) ?? start)
      player.currentTime = start
      await player.play()
    } catch (e) {
      if ((e as Error).name !== 'AbortError') setError('Clip unavailable. Check your connection and retry.')
    }
  }
  function change(next: number) {
    setComplete(next === recipe.steps.length)
    if (next < recipe.steps.length) setIndex(next)
    setError('')
    end.current = 0
    window.scrollTo(0, 0)
  }

  return <div className="shell cooking">
    <div className="cookbar">
      <button className="link" onClick={exit}><ArrowLeft />Exit cook mode</button>
      <ThemeToggle />
    </div>
    <div className="cook-top">
      <h1>{job?.title ?? 'Masala chai'}</h1>
      {recipe.metadata.illustrative && <span className="eyebrow">{job ? 'Demo copy' : 'Illustrated sample'}</span>}
    </div>
    <progress value={complete ? recipe.steps.length : index} max={recipe.steps.length} aria-label="Completed steps" />
    {timer && <div className="timer">
      <Timer />
      <span>Step {timer.step + 1}</span>
      <strong role="timer">{clock(remaining!)}</strong>
      <span role="status">{!remaining && 'Time’s up'}</span>
      <button className="link" onClick={() => setTimer(undefined)}>{remaining ? 'Stop timer' : 'Dismiss'}</button>
    </div>}
    {complete ? <section className="finished panel">
      <CircleCheck className="check" />
      <h2>All recorded steps complete</h2>
      <button className="btn" onClick={exit}>Back to recipe</button>
      <button className="link" onClick={() => change(index)}><RotateCcw />Revisit last step</button>
    </section> : <div className="cook-layout">
      <section className="panel cook-step">
        <div aria-live="polite">
          <p className="eyebrow">Step {index + 1} of {recipe.steps.length}</p>
          <h2>{step.instruction}</h2>
          {recipe.ingredients.filter(i => step.ingredient_ids.includes(i.id)).map(item =>
            <p key={item.id}>{item.name} · {quantity(item)}</p>)}
          {step.cue && <p className="cue">Stop condition · {step.cue}</p>}
          {step.observed_state && <p>Observed · {step.observed_state}</p>}
          {step.prohibitions?.map((note, i) => <p className="flag" key={i}>Avoid · {note}</p>)}
          {unresolved.map(q => <p key={q.id} className="flag">Unconfirmed · {q.question}</p>)}
        </div>
        {step.timer_seconds != null && !timer && <button className="btn secondary" onClick={() => {
          const start = Date.now()
          setNow(start)
          setTimer({ step: index, end: start + step.timer_seconds! * 1000 })
        }}><Timer />Start timer · {clock(step.timer_seconds)}</button>}
        <div className="cook-controls">
          <button className="btn secondary" disabled={!index} onClick={() => change(index - 1)}><ArrowLeft />Back</button>
          <button className="btn" onClick={() => change(index + 1)}>
            {index + 1 === recipe.steps.length ? 'Finish' : 'Next step'}<ArrowRight />
          </button>
        </div>
      </section>
      <section className="panel cook-clip">
        <video ref={video} playsInline key={index} src={media} controls preload="metadata"
          aria-label="Original clip" onLoadedMetadata={e => {
            e.currentTarget.currentTime = step.start ?? step.narration_start ?? 0
          }} onError={() => setError('Clip unavailable. Refresh the video link to retry.')}
          onTimeUpdate={e => {
            const player = e.currentTarget
            if (end.current && player.currentTime >= end.current) player.pause()
          }} onPause={() => { end.current = 0 }} />
        {error ? <ErrorBox message={error} retry={replay} /> :
          <button className="link" onClick={replay}><Play />{step.start == null ? 'Replay narration' : 'Replay clip'}</button>}
        <blockquote lang="hi">{step.quote}</blockquote>
      </section>
      {!!recipe.ingredients.length && <section className="panel checklist">
        <div className="panel-head">
          <h2>Ingredients</h2><span><span key={checked.length} className="count">{checked.length}</span> / {recipe.ingredients.length}</span>
        </div>
        {recipe.ingredients.map(item => <label key={item.id}>
          <input className="sr-only" type="checkbox" checked={checked.includes(item.id)}
            onChange={e => setChecked(e.target.checked ? [...checked, item.id] : checked.filter(id => id !== item.id))} />
          <span className="box">{checked.includes(item.id) && <Check className="check" />}</span>
          <span>{item.name}</span><span className="ml-auto">{quantity(item)}</span>
        </label>)}
      </section>}
    </div>}
  </div>
}
