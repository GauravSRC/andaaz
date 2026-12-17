import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, BookOpen, CirclePlay, Clapperboard, Heart, Languages, Play, Search, Upload, X } from 'lucide-react'
import { api, config } from './api'
import { type Job, stage } from './model'
import { ErrorBox, Loading, useApp } from './ui'
import { Actions } from './Actions'

function Hero() {
  const { login, go } = useApp()
  return <section className="shell hero">
    <div className="intro">
      <p className="eyebrow"><span className="rule" />Hindi &amp; Hinglish</p>
      <h1>From video<br />to <em>recipe.
        <svg viewBox="0 0 220 17" aria-hidden="true">
          <path fill="currentColor" d="M1 14Q64 -4 162 3Q200 5 218 10Q157 4 134 6Q165 6 190 10Q108 4 6 16Z"/>
        </svg>
      </em></h1>
      <p className="lead">Turn a cooking video into a step-by-step recipe. Replay the clip behind each instruction and fill in the details only you know.</p>
      <div className="actions">
        <button className="btn primary" onClick={() => login('/upload')}
          onPointerMove={e => {
            if (!matchMedia('(pointer:fine) and (prefers-reduced-motion:no-preference)').matches) return
            const el = e.currentTarget, r = el.getBoundingClientRect()
            el.style.setProperty('--x', (e.clientX - r.x - r.width / 2) * .05 + 'px')
            el.style.setProperty('--y', (e.clientY - r.y - r.height / 2) * .1 + 'px')
          }} onPointerLeave={e => e.currentTarget.removeAttribute('style')}>
          <span><Upload />Upload video</span>
        </button>
        <button className="btn secondary" onClick={() => go('/sample')}><CirclePlay />View sample</button>
      </div>
    </div>
    <button className="feature" aria-label="Explore the illustrated Masala chai sample" onClick={() => go('/sample')}>
      <img src="/sample.jpg" alt="A steaming glass of masala chai with ginger and whole spices" fetchPriority="high" />
      <span className="film-label"><Clapperboard size={15} />Illustrative sample</span>
      <span className="caption">
        <span className="play"><Play fill="currentColor" /></span>
        <span><strong>Masala chai</strong><span className="film-meta">Hindi <b>·</b> 4 steps <b>·</b> 0:20</span></span>
        <ArrowUpRight className="ml-auto" />
      </span>
    </button>
  </section>
}

const guide = [
  [Clapperboard, 'Start with a video', 'Choose a short cooking clip with Hindi or Hinglish narration.'],
  [Languages, 'Check each step', 'Compare what the cook says with what happens on screen.'],
  [BookOpen, 'Make it yours', 'Confirm unclear details and cook one step at a time.'],
] as const

function Guide() {
  return <section id="guide" tabIndex={-1} className="guide">
    <div className="shell">
      <h2 className="sr-only">How it works</h2>
      <ol>{guide.map(([Icon, title, text]) => <li key={title}>
        <span className="guide-icon"><Icon /></span>
        <div><h3>{title}</h3><p>{text}</p></div>
      </li>)}</ol>
    </div>
  </section>
}

function RecipeCard({ job, update, remove }: { job: Job; update: (updated: Job) => void; remove: () => void }) {
  const { go } = useApp()
  const [deleted, setDeleted] = useState(false)
  const [swipe, setSwipe] = useState(0)
  const origin = useRef<{ x: number; y: number } | null>(null)
  const dragged = useRef(false)
  return <article className={'card' + (deleted ? ' removed' : '')} aria-label={job.title}
    onTouchStart={e => {
      dragged.current = false
      origin.current = { x: e.touches[0].clientX, y: e.touches[0].clientY }
    }}
    onTouchEnd={e => {
      const start = origin.current, last = e.changedTouches[0]
      if (start && start.x - last.clientX > 65 && Math.abs(start.y - last.clientY) < 35) {
        dragged.current = true
        setSwipe(n => n + 1)
      }
      origin.current = null
    }}>
    <button className="card-main" onClick={e => {
      if (!dragged.current || e.detail === 0) go((job.status === 'ready' ? '/recipe/' : '/job/') + job.id)
      dragged.current = false
    }}>
      <span className="eyebrow">{job.language === 'hi' ? 'Hindi' : 'Hinglish'} · {stage[job.status]}</span>
      <h3>{job.title}</h3>
      <span>{new Date(job.created).toLocaleDateString(undefined, { dateStyle: 'medium' })}</span>
    </button>
    <Actions job={job} update={update} swipe={swipe} remove={() => {
      setDeleted(true)
      window.setTimeout(remove, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 200)
    }} />
  </article>
}

function Library() {
  const { signedIn, login } = useApp()
  const [jobs, setJobs] = useState<Job[]>()
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [favorite, setFavorite] = useState(false)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!signedIn) return
    let ignore = false
    setError('')
    api<Job[]>('/jobs').then(list => { if (!ignore) setJobs(list) })
      .catch(e => { if (!ignore) setError(e.message) })
    return () => { ignore = true }
  }, [signedIn, retry])
  const filtered = (jobs || []).filter(job => (!favorite || job.favorite) &&
    job.title.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
  return <section id="library" tabIndex={-1} className="shell library">
    <div className="shelf-head">
      <h2>My recipes {signedIn && jobs && <span className="count" key={jobs.length}>{jobs.length}</span>}</h2>
      {signedIn && <div className="actions">
        <label className="search"><Search size={19} /><input type="search" placeholder="Search recipes"
          aria-label="Search recipes" value={query} onChange={e => setQuery(e.target.value)} /></label>
        <button className="btn secondary small" aria-pressed={favorite} onClick={() => setFavorite(!favorite)}>
          <Heart />Favorites
        </button>
      </div>}
    </div>
    {!signedIn ? <div className="empty"><BookOpen />
      <p>Sign in to save your recipes and pick up where you left off.</p>
      <button className="link" onClick={() => login('/#library')}>Sign in</button>
    </div> : error ? <ErrorBox message={error} retry={() => setRetry(r => r + 1)} /> : !jobs ?
      <Loading /> : !filtered.length ? <div className="empty">
        <BookOpen />
        {query || favorite ? <><p>No matching recipes.</p>
          <button className="link" onClick={() => { setQuery(''); setFavorite(false) }}><X />Clear filters</button></>
          : <><p>Start your collection with a cooking video.</p>
            <button className="link" onClick={() => login('/upload')}>Upload video</button></>}
      </div> : <div className="cards">
        {filtered.map(job => <RecipeCard key={job.id} job={job}
          update={next => setJobs(list => list?.map(row => row.id === next.id ? next : row))}
          remove={() => setJobs(list => list?.filter(row => row.id !== job.id))} />)}
      </div>}
  </section>
}

export function Home() {
  const { signedIn } = useApp()
  return <>
    <Hero />
    {signedIn ? <><Library /><Guide /></> : <><Guide /><Library /></>}
    <footer className="shell">
      <span>Andaaz</span><span>{config.mode === 'demo' ? 'Local demo · Illustrated sample only'
        : config.mode === 'local' ? 'Local workspace' : 'Private pilot'}</span>
    </footer>
  </>
}
