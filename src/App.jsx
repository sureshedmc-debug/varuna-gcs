import { useEffect, useState, lazy, Suspense } from 'react'
import { motion } from 'framer-motion'
import { ToastProvider } from './components/Toast'
import { SystemProvider, useSystem } from './components/SystemContext'
import { BoatProvider, useBoat } from './components/BoatContext'
import { BoatVisionProvider } from './components/BoatVisionContext'
import { BoatDriveProvider } from './components/BoatDriveContext'
import { WarningBanner, deriveWarnings } from './components/WarningBanner'
import { Rail } from './components/Rail'
import { TopBar } from './components/TopBar'
import { registerNavigator } from './lib/planDraftStore'
import { startDataRecorders } from './lib/liveMissionPlan'
import { lockData } from './lib/dataLock'
import { ErrorBoundary } from './components/ErrorBoundary'
import OpsAlert from './components/OpsAlert'
import BoatEventWatcher from './components/bot/BoatEventWatcher'

import { wakeWordEnabled } from './lib/assistant/wakeWord'

const VoiceAssistant = lazy(() => import('./components/VoiceAssistant'))
const BackgroundDetect = lazy(() => import('./components/BackgroundDetect'))
import IntroScreen from './screens/IntroScreen'
import MissionControlScreen from './screens/MissionControlScreen'
import SystemScreen from './screens/SystemScreen'

// Lazy load heavy screens with AI models
const LiveScreen = lazy(() => import('./screens/LiveScreen'))
const MissionScreen = lazy(() => import('./screens/MissionScreen'))
const DetectionsScreen = lazy(() => import('./screens/DetectionsScreen'))
const ReplayScreen = lazy(() => import('./screens/ReplayScreen'))
const BoatVisionScreen = lazy(() => import('./screens/BoatVisionScreen'))
const DataScreen = lazy(() => import('./screens/DataScreen'))
// The Boat tab (drone -> boat collection: live camera, matching, messages).
const BoatOpsScreen = lazy(() => import('./screens/BoatOpsScreen'))
// Water Quality: the turbidity probe on the boat's Pixhawk, live + stored.
const WaterQualityScreen = lazy(() => import('./screens/WaterQualityScreen'))

// The public website (Vercel, `vite build --mode site`) wraps the app in a
// landing page, Explore Varuna and a sign-in gate. Other builds never load it.
const SITE = import.meta.env.VITE_SITE === '1'
const SiteApp = SITE ? lazy(() => import('./site/SiteApp')) : null

const SCREENS = {
  home: MissionControlScreen,
  live: LiveScreen,
  mission: MissionScreen,
  boat: BoatOpsScreen,
  vision: BoatVisionScreen,
  water: WaterQualityScreen,
  detections: DetectionsScreen,
  replay: ReplayScreen,
  data: DataScreen,
  system: SystemScreen,
}
// Old tab names (the former Boat, Collect, Boat Ops and Water Lab tabs) still
// arrive from links and the assistant: send them somewhere that exists.
const TAB_ALIAS = { collect: 'boat', ops: 'boat' }
const tabFor = (t) => TAB_ALIAS[t] || (SCREENS[t] ? t : 'home')
// Live drone / boat telemetry (flight mode, link, warnings, boat pop-ups) shows
// only where the operator flies and drives: the Live and Boat tabs.
const TELEMETRY_TABS = new Set(['live', 'boat'])

// Only this small component listens to the live system state for the banner,
// so telemetry updates don't re-render the whole shell (rail, top bar, screen).
function SystemWarnings() {
  const { pi, backendReachable } = useSystem()
  return <WarningBanner warnings={deriveWarnings({ pi: pi.data, backendReachable })} />
}

// While the boat's live collect runs, the drone's AI keeps finding plastic for
// it on every tab (the Live tab runs its own detection, so not there).
function LiveCollectDetect({ tab, onOpen }) {
  const boat = useBoat()
  const state = boat.reachable === true ? boat.live?.state : null
  // Also whenever the Boat tab is open, so its "Drone saw this" box fills as soon
  // as the drone camera sees plastic (even before START).
  if (tab === 'live' || (tab !== 'boat' && state !== 'running' && state !== 'returning')) return null
  return (
    <Suspense fallback={null}>
      <BackgroundDetect onOpen={onOpen} />
    </Suspense>
  )
}

function Shell({ onLock }) {
  const [tab, setTabRaw] = useState('home')
  const setTab = (t) => setTabRaw(tabFor(t))
  // Sidebar auto-hides on desktop unless pinned; on phones it's a drawer from the hamburger.
  const [navPinned, setNavPinned] = useState(() => {
    try {
      return localStorage.getItem('varuna.navPinned') === '1'
    } catch {
      return false
    }
  })
  const [navOpen, setNavOpen] = useState(false)
  function pinNav(next) {
    setNavPinned(next)
    try {
      localStorage.setItem('varuna.navPinned', next ? '1' : '0')
    } catch {
      /* private mode */
    }
  }
  const [wakeSignal, setWakeSignal] = useState(0) // bump to wake / dismiss the voice orb
  const [wakeWordOn, setWakeWordOn] = useState(wakeWordEnabled)
  const [wakeState, setWakeState] = useState('off') // listening | off | blocked | unsupported
  function toggleWakeWord() {
    const next = !wakeWordOn
    setWakeWordOn(next)
    try {
      localStorage.setItem('varuna.wakeWord', next ? '1' : '0')
    } catch {
      /* private mode */
    }
  }
  // Lets the AI assistant switch tabs (e.g. open Missions after planning).
  useEffect(() => registerNavigator((t) => setTabRaw(tabFor(t))), [])
  // Missions, coordinates and detections → the local CSV store.
  useEffect(() => startDataRecorders(), [])
  const Screen = SCREENS[tab]
  const fullBleed = tab === 'live' || tab === 'mission' || tab === 'boat' || tab === 'vision'

  return (
    <div className="relative min-h-screen">
      {tab === 'home' ? <div className="ambient" /> : <div className="sx-pagebg" />}
      <TopBar
        onLock={onLock}
        onMenu={() => setNavOpen(true)}
        navPinned={navPinned}
        onAssistant={() => setWakeSignal((n) => n + 1)}
        wakeState={wakeWordOn ? wakeState : 'off'}
        onToggleWake={toggleWakeWord}
        showTelemetry={TELEMETRY_TABS.has(tab)}
      />
      <Rail
        active={tab}
        onChange={setTab}
        pinned={navPinned}
        onPinnedChange={pinNav}
        mobileOpen={navOpen}
        onMobileOpenChange={setNavOpen}
      />
      {TELEMETRY_TABS.has(tab) && <SystemWarnings />}
      <main
        className={`relative z-10 pt-[56px] transition-[padding] duration-500 ease-[cubic-bezier(.16,1,.3,1)] ${navPinned ? 'md:pl-[244px]' : 'md:pl-[28px]'} ${fullBleed ? 'px-2 pb-2 md:pr-2' : 'px-2.5 pb-4 md:pr-4'}`}
      >
        {/* No exit animation: the new tab starts loading the moment it is picked
            (waiting for the old one to fade out made every switch feel slow). */}
          <motion.div
            key={tab}
            className="sx-tabpage"
            data-tab={tab}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ type: 'tween', ease: 'easeOut', duration: 0.15 }}
          >
            <ErrorBoundary key={tab}>
              <Suspense fallback={
                <div className="flex h-[60vh] items-center justify-center">
                  <div className="text-center">
                    <div className="mb-3 inline-block h-8 w-8 animate-spin rounded-full border-4 border-solid border-current border-r-transparent align-[-0.125em] motion-reduce:animate-[spin_1.5s_linear_infinite]" style={{ color: 'var(--accent-hex)' }} />
                    <p className="text-sm text-muted">Loading...</p>
                  </div>
                </div>
              }>
                <Screen onNavigate={setTab} />
              </Suspense>
            </ErrorBoundary>
          </motion.div>
      </main>
      <LiveCollectDetect tab={tab} onOpen={() => setTab('live')} />
      <BoatEventWatcher />
      <OpsAlert hidden={tab !== 'live'} onOpen={() => setTab('boat')} />
      <Suspense fallback={null}>
        <VoiceAssistant tab={tab} showTelemetry={TELEMETRY_TABS.has(tab)} wakeSignal={wakeSignal} wakeWordOn={wakeWordOn} onWakeState={setWakeState} />
      </Suspense>
    </div>
  )
}

function entered() {
  try {
    return sessionStorage.getItem('varuna.entered') === '1'
  } catch {
    return false
  }
}

/** The app itself: live system state around the shell. */
function AppShell({ onLock }) {
  return (
    <ToastProvider>
      <SystemProvider>
        <BoatProvider>
          <BoatVisionProvider>
            <BoatDriveProvider>
              <Shell onLock={onLock} />
            </BoatDriveProvider>
          </BoatVisionProvider>
        </BoatProvider>
      </SystemProvider>
    </ToastProvider>
  )
}

export default function App() {
  if (SITE) {
    return (
      <Suspense fallback={<div style={{ position: 'fixed', inset: 0, background: '#000' }} />}>
        <SiteApp renderApp={(onLock) => <AppShell onLock={() => { lockData(); onLock() }} />} />
      </Suspense>
    )
  }
  return <DesktopApp />
}

function DesktopApp() {
  const [active, setActive] = useState(entered())

  // Intro / activation screen first. Click anywhere → activate → home page.
  if (!active) {
    return (
      <IntroScreen
        onActivate={() => {
          try {
            sessionStorage.setItem('varuna.entered', '1')
          } catch {
            /* private mode */
          }
          setActive(true)
        }}
      />
    )
  }

  function lock() {
    lockData() // the Data tab asks for its PIN again
    try {
      sessionStorage.removeItem('varuna.entered')
    } catch {
      /* private mode */
    }
    setActive(false)
  }

  return <AppShell onLock={lock} />
}
