import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, Check, Film, LoaderCircle, Trash2, UploadCloud } from 'lucide-react'
import { api, config } from './api'
import { clock, stage, techniqueHash, techniqueLabel, type Job } from './model'
import { ErrorBox, Loading, useApp } from './ui'

type Grant = { url: string; fields: Record<string, string> }
type Clip = { file: File; url: string; duration: number; licensed: boolean }

function sendFile(grant: Grant, file: File, progress: (percent: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const body = new FormData()
    for (const [key, value] of Object.entries(grant.fields)) body.append(key, value)
    body.append('file', file)
    const xhr = new XMLHttpRequest()
    xhr.open('POST', grant.url)
    xhr.timeout = 300000
    xhr.upload.onprogress = e => {
      if (e.lengthComputable) progress(Math.floor(100 * e.loaded / e.total))
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve()
      else reject(Error(xhr.status === 403 ? 'Upload permission expired. Please retry.'
        : 'Upload rejected. Check the video and retry.'))
    }
    xhr.onerror = xhr.ontimeout = () => reject(Error('Upload interrupted. Please retry.'))
    xhr.send(body)
  })
}

async function inspect(file: File): Promise<Clip> {
  if (!['video/mp4', 'video/webm', 'video/quicktime'].includes(file.type))
    throw Error('Choose an MP4, WebM or MOV video.')
  if (!file.size || file.size > config.maxBytes)
    throw Error('Choose a non-empty video within the size limit.')
  const url = URL.createObjectURL(file)
  const video = document.createElement('video')
  try {
    await new Promise<void>((resolve, reject) => {
      video.preload = 'metadata'
      video.onloadedmetadata = () => resolve()
      video.onerror = () => reject(Error('Can’t preview this file. Try an MP4 with H.264 video.'))
      video.src = url
    })
    if (!Number.isFinite(video.duration) || !video.videoWidth || video.duration <= 0)
      throw Error('Video duration unavailable. Please re-export your clip.')
    if (video.duration > config.maxSeconds)
      throw Error('Trim the video to ' + config.maxSeconds + ' seconds or less and try again.')
    let licensed = false
    if (file.size === 6833990) {
      const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()))
      licensed = Array.from(hash, b => b.toString(16).padStart(2, '0')).join('') === techniqueHash
    }
    return { file, duration: video.duration, url, licensed }
  } catch (e) {
    URL.revokeObjectURL(url)
    throw e
  }
}

export function Upload() {
  const { go } = useApp()
  const demo = config.mode === 'demo'
  const input = useRef<HTMLInputElement>(null)
  const [clip, setClip] = useState<Clip>()
  const [title, setTitle] = useState(demo ? 'Masala chai' : '')
  const [permission, setPermission] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [language, setLanguage] = useState('hi')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [progress, setProgress] = useState<number>()
  const active = useRef(true)
  const [grantId, setGrantId] = useState('')
  const [sent, setSent] = useState(false)

  useEffect(() => () => { active.current = false }, [])
  useEffect(() => () => { if (clip) URL.revokeObjectURL(clip.url) }, [clip])

  async function choose(file?: File) {
    setError('')
    setBusy('Checking preview…')
    try {
      if (demo) {
        const response = await fetch('/sample.mp4')
        if (!response.ok) throw Error('Sample unavailable. Please retry.')
        file = new File([await response.blob()], 'chai.mp4', { type: 'video/mp4' })
      }
      if (!file) return
      const valid = await inspect(file)
      if (active.current) setClip(valid)
      else URL.revokeObjectURL(valid.url)
    } catch (e) { setError((e as Error).message) }
    finally { setBusy('') }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy || !clip || !permission || !title.trim()) return
    setBusy('Preparing upload…')
    setError('')
    try {
      let id = grantId
      if (!sent) {
        const { job, upload } = await api<{ job: Job; upload: Grant }>('/jobs', 'POST', {
          title: title.trim(), language, permission, size: clip.file.size, mime: clip.file.type,
        })
        id = job.id
        setGrantId(id)
        setProgress(0)
        try { await sendFile(upload, clip.file, setProgress) }
        catch (e) {
          await api('/jobs/' + id, 'DELETE').catch(() => {})
          throw e
        }
        setSent(true)
        setProgress(undefined)
      }
      setBusy('Starting processing…')
      await api('/jobs/' + id + '/finalize', 'POST')
      if (active.current) go('/job/' + id)
    } catch (e) { setError((e as Error).message) }
    finally { setProgress(undefined); setBusy('') }
  }

  return <div className="page narrow">
    <button className="back" onClick={() => go('/')}><ArrowLeft />Home</button>
    <h1>Upload a video</h1>
    <p>{demo ? 'Try an editable copy of the illustrated sample. The demo accepts only this clip and uses fixed observations.'
      : 'Choose a short cooking demonstration with audible Hindi or Hinglish narration.'}</p>
    <form onSubmit={submit} className="panel upload">
      <fieldset disabled={!!busy || sent}>
        {clip ? <div className="preview">
          <video src={clip.url} controls playsInline aria-label="Video preview" />
          <div className="flex items-center gap-3"><Film size={18} />
            <span className="flex-1 truncate">{clip.file.name}</span>
            <span>{clock(clip.duration)}</span>
            <button type="button" className="icon" aria-label="Remove clip" onClick={() => {
              setClip(undefined); setPermission(false); setError('')
            }}><Trash2 /></button>
          </div>
        </div> : <>
          <input ref={input} hidden type="file" accept="video/mp4,video/webm,video/quicktime"
            onChange={e => { void choose(e.target.files?.[0]); e.target.value = '' }} />
          <button type="button" className={'drop' + (dragging ? ' dragging' : '')}
            onClick={() => demo ? choose() : input.current?.click()}
            onDragOver={e => { e.preventDefault(); if (!demo) setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={e => {
              e.preventDefault()
              setDragging(false)
              if (!demo) void choose(e.dataTransfer.files[0])
            }}>
            <UploadCloud />
            <strong>{demo ? 'Use sample video' : 'Drop a video or choose a file'}</strong>
            <span>{demo ? 'Masala chai · 20 seconds' : 'MP4, WebM or MOV'}</span>
          </button>
        </>}
        <p className="small-text">Up to {config.maxSeconds} seconds · {config.maxBytes / 1048576} MiB maximum</p>
        {!demo && <p className="small-text">Use a narrated clip up to 1080p and 60 fps. MP4 with H.264 and AAC works best. Export within 30 days, before your recording and recipe expire.</p>}
        <div className="fields">
          <label>Recipe title<input required maxLength={80} placeholder="e.g. Sunday poha" value={title}
            onChange={e => setTitle(e.target.value)} /></label>
          <label>Language<select value={language} disabled={demo}
            onChange={e => setLanguage(e.target.value)}>
            <option value="hi">Hindi</option><option value="hinglish">Hinglish</option>
          </select></label>
        </div>
        <p className="small-text">{demo ? 'Your copy stays on this computer. No recording is sent to an AI provider.'
          : <>Gemini receives transcript text and selected frames. Google may use free-tier inputs and outputs to improve products, including human review. Keep personal or sensitive data out of the clip. <a href="https://aistudio.google.com/docs/terms" target="_blank" rel="noreferrer">Provider terms</a></>}</p>
        <label className="consent"><input type="checkbox" required checked={permission} onChange={e => setPermission(e.target.checked)} />
          {demo ? 'I agree to process a local demo copy.' : clip?.licensed ?
            techniqueLabel + ' I authorize processing this cropped CC BY 2.0 excerpt for the pilot.' :
            'I’m 18 or older, have permission from everyone recorded and agree to this processing for the professional pilot.'}
        </label>
      </fieldset>
      {error && <ErrorBox message={error} />}
      <button type="submit" className="btn w-full" disabled={!clip || !permission || !title.trim() || !!busy}>
        {progress != null ? <><progress aria-label="Upload progress" max="100" value={progress} />{progress}%</> :
          busy || (sent ? 'Retry processing' : 'Upload & process')}
      </button>
    </form>
  </div>
}

export function Processing({ id }: { id: string }) {
  const stages: Job['status'][] = config.mode === 'demo' ? ['queued', 'match', 'ready']
    : ['queued', 'validate', 'transcribe', 'frames', 'speech', 'vision', 'match', 'ready']
  const { go } = useApp()
  const [job, setJob] = useState<Job>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let timer = 0, ignore = false
    setError('')
    async function poll() {
      try {
        const current = await api<Job>('/jobs/' + id)
        if (ignore) return
        setJob(current)
        if (current.status === 'ready') go('/recipe/' + id)
        else if (!['failed', 'cancelled', 'uploading', 'deleting'].includes(current.status))
          timer = window.setTimeout(poll, 1500)
      } catch (e) { if (!ignore) setError((e as Error).message) }
    }
    void poll()
    return () => { ignore = true; clearTimeout(timer) }
  }, [go, id, retry])
  const terminal = job && ['failed', 'cancelled', 'uploading', 'deleting'].includes(job.status)
  return <div className="page narrow">
    <button className="back" onClick={() => go('/#library')}><ArrowLeft />My recipes</button>
    <h1>{job?.title || 'Opening video…'}</h1>
    {error ? <ErrorBox message={error} retry={() => setRetry(n => n + 1)} /> :
      job ? <div className="panel">
        <h2 role="status">{stage[job.status]}</h2>
        {job.error && <ErrorBox message={job.error} />}
        {terminal ? <>
          {job.status === 'deleting' && <p>Deletion is incomplete. Retry Delete from My recipes.</p>}
          {job.status === 'uploading' && <p>The upload hasn’t finished. Complete it in the original tab or start over.</p>}
          <button className="btn" onClick={() => go('/upload')}>Start another upload</button>
        </> : <>
          <p>{config.mode === 'demo' ? 'Using sample observations with the local matcher.' :
            'You can leave this page and reopen the job from My recipes.'}</p>
          <ol className="stage-list">
            {stages.map((item, i) => <li key={item} aria-current={item === job.status ? 'step' : undefined}>
              {item === job.status ? <LoaderCircle className="spin" /> :
                i < stages.findIndex(s => s === job.status) ? <Check /> : <span>{i + 1}</span>}{stage[item]}
            </li>)}
          </ol>
          <button className="link" onClick={async () => {
            try {
              await api('/jobs/' + id + '/cancel', 'POST')
              setRetry(n => n + 1)
            } catch (e) { setError((e as Error).message) }
          }}>Cancel processing</button>
          <p className="small-text">A provider request already in progress may finish.</p>
        </>}
      </div> : <Loading />}
  </div>
}
