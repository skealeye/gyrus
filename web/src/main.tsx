import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { applyMotion } from './ui/motion'
import { bootVars } from './theme/settings'
import { bootStyles } from './settings/styles'
import { SettingsProvider } from './theme/SettingsContext'
import { preloadWhenIdle } from './overlays'
import { ErrorBoundary } from './ErrorBoundary'
import './capture' // installs the window callbacks Python calls back into, before any capture button mounts

function showBootError(e: unknown) {
  const root = document.getElementById('root')
  if (root) root.textContent = 'Gyrus failed to start: ' + (e instanceof Error ? e.stack || e.message : String(e))
}
window.addEventListener('error', (ev) => {
  if (!document.getElementById('root')?.hasChildNodes()) showBootError(ev.error ?? ev.message)
})

try {
  bootVars() // the last theme's variables, before the first paint
  applyMotion()
  bootStyles() // the last frame, corners, density and alert styles
} catch (e) {
  showBootError(e)
}

preloadWhenIdle() // the overlays' code, in the background once the first terminals are up

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <SettingsProvider>
        <App />
      </SettingsProvider>
    </ErrorBoundary>
  </StrictMode>,
)
