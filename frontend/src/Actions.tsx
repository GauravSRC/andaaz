import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { ChefHat, Ellipsis, FileJson, FileText, Heart, Printer, Trash2 } from 'lucide-react'
import { api } from './api'
import { download } from './export'
import { type Job, type Recipe } from './model'
import { Dialog, ErrorBox, useApp } from './ui'

type Controls = {
  job?: Job
  update: (updated: Job) => void
  remove: () => void
  recipe?: Recipe
  swipe?: number
}

export function Actions({ job, update, remove, recipe, swipe }: Controls) {
  const { go, notify } = useApp()
  const [opened, setOpened] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [busy, setBusy] = useState(false)
  const menu = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const id = useId()

  useEffect(() => { if (swipe) setOpened(true) }, [swipe])
  function close() {
    setOpened(false)
    trigger.current?.focus({ preventScroll: true })
  }
  useLayoutEffect(() => {
    if (!opened) return
    const panel = menu.current!
    const button = trigger.current!
    function position() {
      const r = button.getBoundingClientRect()
      const y = r.bottom + 7 + panel.offsetHeight > innerHeight - 8 ? r.top - 7 - panel.offsetHeight : r.bottom + 7
      const x = Math.max(8, Math.min(innerWidth - panel.offsetWidth - 8, r.right - panel.offsetWidth))
      panel.style.left = x + 'px'
      panel.style.top = Math.max(8, y) + 'px'
      panel.style.transformOrigin = y < r.top ? 'bottom right' : 'top right'
    }
    function outside(e: Event) {
      if (!panel.contains(e.target as Node) && !button.contains(e.target as Node)) setOpened(false)
    }
    position()
    panel.querySelector('button')?.focus({ preventScroll: true })
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    document.addEventListener('pointerdown', outside)
    document.addEventListener('focusin', outside)
    return () => {
      window.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('focusin', outside)
    }
  }, [opened])

  async function favorite() {
    if (!job || busy) return
    setBusy(true)
    try {
      const changed = await api<Job>('/jobs/' + job.id + '/favorite', 'PUT', { favorite: !job.favorite })
      update(changed)
      notify(changed.favorite ? 'Added to favorites' : 'Removed from favorites')
    } catch (e) { notify((e as Error).message, true) }
    finally { setBusy(false) }
  }

  async function exportRecipe(kind: 'json' | 'md' | 'print') {
    close()
    if (!recipe) return
    try {
      const current = job ? await api<Recipe>('/jobs/' + job.id + '/recipe') : recipe
      if (current.version !== recipe.version) throw Error('Reload to export the latest saved revision.')
      if (kind === 'print') { window.print(); return }
      download(job?.title || 'Masala chai', current, kind)
      notify((kind === 'md' ? 'Markdown' : 'JSON') + ' download started')
    } catch (e) { notify((e as Error).message, true) }
  }

  return <div className="actions tools" onKeyDown={e => { if (e.key === 'Escape' && opened) close() }}>
    {recipe && !!recipe.steps.length && <button className="btn" onClick={() => go(job ?
      '/recipe/' + job.id + '/cook' : '/sample/cook')}><ChefHat />Cook mode</button>}
    {job?.status === 'ready' && <button className="icon heart" aria-pressed={job.favorite}
      aria-label={job.favorite ? 'Remove from favorites' : 'Add to favorites'} disabled={busy} onClick={favorite}>
      <Heart />
    </button>}
    <button ref={trigger} className="icon" aria-label="Recipe actions" aria-expanded={opened} aria-controls={opened ? id : undefined}
      onClick={() => setOpened(!opened)}><Ellipsis /></button>
    {opened && <div id={id} ref={menu} className="menu" role="group" aria-label="Recipe actions">
      {recipe && <>
        <button onClick={() => exportRecipe('md')}><FileText />Export Markdown</button>
        <button onClick={() => exportRecipe('json')}><FileJson />Export JSON</button>
        <button onClick={() => exportRecipe('print')}><Printer />Print recipe</button>
      </>}
      {!recipe && job?.status === 'ready' && <button onClick={() => go('/recipe/' + job.id + '/cook')}>
        <ChefHat />Cook mode</button>}
      {job && <button className="danger" onClick={() => { close(); setDeleting(true) }}><Trash2 />Delete</button>}
    </div>}
    {deleting && job && <ConfirmDelete job={job} close={() => setDeleting(false)} removed={remove} />}
  </div>
}

function ConfirmDelete({ job, close, removed }: { job: Job; close: () => void; removed: () => void }) {
  const { notify } = useApp()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [holding, setHolding] = useState(false)
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  function cancelHold() {
    window.clearTimeout(timer.current)
    setHolding(false)
  }
  async function erase() {
    if (busy) return
    cancelHold()
    setBusy(true)
    try {
      await api('/jobs/' + job.id, 'DELETE')
      close()
      removed()
      notify('Deleted recording and recipe')
    } catch (e) { setError((e as Error).message); setBusy(false) }
  }
  return <Dialog title="Delete this recording?" close={() => { if (!busy) close() }}>
    <p>This permanently deletes “{job.title}”, its source video and all saved revisions.</p>
    {error && <ErrorBox message={error} />}
    <div className="actions">
      <button className="btn secondary" disabled={busy} onClick={close}>Cancel</button>
      <button className={'btn confirm' + (holding ? ' holding' : '')} disabled={busy}
        onPointerDown={e => {
          if (!e.isPrimary || e.button !== 0) return
          setHolding(true)
          timer.current = window.setTimeout(erase, 1200)
        }} onPointerLeave={cancelHold} onPointerUp={cancelHold} onPointerCancel={cancelHold}
        onClick={erase}>{busy ? 'Deleting…' : 'Delete permanently'}</button>
    </div>
  </Dialog>
}
