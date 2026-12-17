import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { LogOut, UserRound } from 'lucide-react'
import { authenticated, bootstrap, config, sessionMillis, signIn, signOut } from './api'
import { allowedPath } from './model'
import { Session, ThemeToggle, Dialog, ToastStack, type Toast } from './ui'
import { Home } from './Home'
import { Upload, Processing } from './Upload'
import { Detail } from './Detail'
import './style.css'
import './recipe.css'

function App({ initialError }: { initialError?: string }) {
  const [path, setPath] = useState(location.pathname)
  const [signedIn, setSignedIn] = useState(authenticated())
  const [loginPath, setLoginPath] = useState('')
  const [toasts, setToasts] = useState<Toast[]>([])

  const notify = useCallback((message: string, error = false) => {
    const id = performance.now()
    setToasts(old => [...old.slice(-2), { id, message, error }])
    setTimeout(() => setToasts(old => old.filter(t => t.id !== id)), 4800)
  }, [])
  const go = useCallback((target: string) => {
    history.pushState(null, '', target)
    setPath(location.pathname)
    requestAnimationFrame(() => {
      const section = document.getElementById(location.hash.slice(1) || 'content')
      section?.focus({ preventScroll: true })
      if (location.hash) section?.scrollIntoView()
      else window.scrollTo(0, 0)
    })
  }, [])
  const login = useCallback((target: string) => {
    if (signedIn) go(target)
    else if (config.mode === 'cloud') void signIn(target).catch(() => notify('Could not start sign-in.', true))
    else setLoginPath(target)
  }, [signedIn, go, notify])

  useEffect(() => {
    if (initialError) notify(initialError, true)
    const back = () => setPath(location.pathname)
    const expire = () => {
      setSignedIn(false)
      notify('Session expired. Please sign in again.', true)
    }
    window.addEventListener('popstate', back)
    window.addEventListener('expired', expire)
    return () => {
      window.removeEventListener('popstate', back)
      window.removeEventListener('expired', expire)
    }
  }, [initialError, notify])

  useEffect(() => {
    if (!signedIn) return
    const checkSession = () => {
      if (!authenticated()) window.dispatchEvent(new Event('expired'))
    }
    const timer = window.setTimeout(checkSession, sessionMillis() + 50)
    window.addEventListener('pageshow', checkSession)
    document.addEventListener('visibilitychange', checkSession)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('pageshow', checkSession)
      document.removeEventListener('visibilitychange', checkSession)
    }
  }, [signedIn])

  const demo = config.mode === 'demo'
  const [, route, id, cook] = path.split('/')
  const sample = route === 'sample'
  const cooking = sample ? id === 'cook' : cook === 'cook'
  const home = path === '/'
  const valid = allowedPath(path)
  const canOpen = signedIn || sample || home
  return <Session.Provider value={{ signedIn, go, login, notify }}>
    <a className="skip" href="#content">Skip to content</a>
    {(!cooking || !canOpen) && <header className="shell topbar">
      <button className="brand" onClick={() => go('/')} aria-label="Andaaz home">
        <img src="/mark.svg" width="43" height="43" alt="" />Andaaz
      </button>
      <nav aria-label="Main">
        <button onClick={() => go('/')} aria-current={home ? 'page' : undefined}>Home</button>
        <button onClick={() => go('/#library')}>My recipes</button>
        <button onClick={() => go('/#guide')}>How it works</button>
      </nav>
      <div className="actions">
        <ThemeToggle />
        {signedIn
          ? <button className="btn small secondary" onClick={signOut}><LogOut />Sign out</button>
          : <button className="btn small ink" onClick={() => login('/')}><UserRound />Sign in</button>}
      </div>
    </header>}
    <main id="content" tabIndex={-1} key={path}>
      {!valid ? <div className="page narrow"><h1>Page not found</h1>
        <button className="link" onClick={() => go('/')}>Return home</button></div>
        : !canOpen ? <div className="page narrow"><h1>Sign in to continue</h1>
          <button className="btn" onClick={() => login(path)}>Sign in to Andaaz</button></div>
        : home ? <Home />
        : route === 'upload' ? <Upload />
        : route === 'job' ? <Processing id={id} />
        : <Detail id={sample ? undefined : id} cooking={cooking} />}
    </main>
    {loginPath && <Dialog title={demo ? 'Try the local demo' : 'Use this computer'} close={() => setLoginPath('')}>
      <p>{demo
        ? 'Explore with a disposable copy of our illustrated chai clip. The demo uses fixed observations and runs the real recipe matcher. No external AI calls.'
        : 'This local workspace stores recordings on this computer. Whisper runs locally. Gemini receives selected frames and transcript text.'}</p>
      <p>Anyone using this local server can access the same workspace. No cloud account is used.</p>
      <button className="btn" onClick={async () => {
        await signIn(loginPath)
        setSignedIn(true)
        setLoginPath('')
        go(loginPath)
      }}>{demo ? 'Continue in demo' : 'Continue locally'}</button>
    </Dialog>}
    <ToastStack toasts={toasts} />
  </Session.Provider>
}

const root = createRoot(document.getElementById('root')!)
bootstrap().then(initialError => root.render(<App initialError={initialError} />))
  .catch(() => root.render(<main className="page narrow">
    <h1>Andaaz couldn’t start</h1>
    <p role="alert">Check your connection and the server configuration, then try again.</p>
    <button className="btn" onClick={() => location.reload()}>Retry</button>
  </main>))
