import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { AlertCircle, Check, Moon, Sun, X } from 'lucide-react'

export const Session = createContext({
  signedIn: false,
  go: (_path: string) => {},
  login: (_path: string) => {},
  notify: (_message: string, _error = false) => {},
})
export const useApp = () => useContext(Session)

export function ErrorBox({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="error" role="alert">
    <AlertCircle size={19} /><span>{message}</span>
    {retry && <button className="link" onClick={retry}>Retry</button>}
  </div>
}

export function Dialog({ title, close, children }: {
  title: string; close: () => void; children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    const opener = document.activeElement as HTMLElement | null
    el.showModal()
    return () => {
      el.close()
      opener?.focus({ preventScroll: true })
    }
  }, [])
  return <dialog ref={ref} aria-labelledby="dialog-title" onCancel={e => { e.preventDefault(); close() }}
    onClick={e => { if (e.target === e.currentTarget) close() }}>
    <div className="dialog-inner">
      <div className="flex justify-between items-start gap-3">
        <h2 id="dialog-title">{title}</h2>
        <button className="icon" aria-label="Close" onClick={close}><X /></button>
      </div>
      {children}
    </div>
  </dialog>
}

export function Loading() {
  return <div role="status" aria-label="Loading" className="loading">
    <div className="skeleton" /><div className="skeleton" /><div className="skeleton" />
  </div>
}

export interface Toast { id: number; message: string; error: boolean }
export function ToastStack({ toasts }: { toasts: Toast[] }) {
  return <div role="status" aria-live="polite" className="toast-stack">
    {toasts.map(t => <div className="toast" key={t.id}>
      {t.error ? <AlertCircle /> : <Check className="check" />}{t.message}
    </div>)}
  </div>
}

export function ThemeToggle() {
  const root = document.documentElement
  const [dark, setDark] = useState(root.dataset.theme === 'dark')
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme:dark)')
    function change() {
      if (!localStorage.getItem('theme')) {
        setDark(media.matches)
        root.dataset.theme = media.matches ? 'dark' : 'light'
      }
    }
    media.addEventListener('change', change)
    return () => media.removeEventListener('change', change)
  }, [root])
  return <button className="icon theme" aria-label={dark ? 'Use light theme' : 'Use dark theme'}
    onClick={event => {
      const swap = () => {
        setDark(!dark)
        root.dataset.theme = dark ? 'light' : 'dark'
        localStorage.setItem('theme', root.dataset.theme)
      }
      if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
        swap()
        return
      }
      const rect = event.currentTarget.getBoundingClientRect()
      root.style.setProperty('--origin', rect.left + rect.width / 2 + 'px ' + (rect.top + rect.height / 2) + 'px')
      document.startViewTransition(() => flushSync(swap))
    }}>{dark ? <Sun /> : <Moon />}</button>
}
