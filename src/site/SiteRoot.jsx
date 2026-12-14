// The website's root (site build only: vite.config.js points main.jsx's `./App`
// here). The pages load straight away; the ground-control app and everything it
// pulls in is fetched only when someone opens it.
import { lazy, Suspense } from 'react'
import SiteApp from './SiteApp'
import { lockData } from '../lib/dataLock'

const AppShell = lazy(() => import('../App').then((m) => ({ default: m.AppShell })))

export default function SiteRoot() {
  return (
    <SiteApp
      renderApp={(onLock) => (
        <Suspense fallback={<div style={{ position: 'fixed', inset: 0, background: '#000' }} />}>
          <AppShell onLock={() => { lockData(); onLock() }} />
        </Suspense>
      )}
    />
  )
}
