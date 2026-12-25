import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './layout/AppShell'
import { RequireAdmin, RequireLogin } from './RequireLogin'
import { Login } from './pages/Login'
import { ToastProvider } from './ui'
import './styles/base.css'

// Each page is its own chunk and its own folder under pages/.
const Landing = lazy(() => import('./pages/Landing'))
const Studio = lazy(() => import('./pages/Studio'))
const Control = lazy(() => import('./pages/Control'))
const Compare = lazy(() => import('./pages/Compare'))
const Musicality = lazy(() => import('./pages/Musicality'))
const Coach = lazy(() => import('./pages/Coach'))
const Repertoire = lazy(() => import('./pages/Repertoire'))
const Arena = lazy(() => import('./pages/Arena'))
const Pulse = lazy(() => import('./pages/Pulse'))
const Progress = lazy(() => import('./pages/Progress'))
const Academy = lazy(() => import('./pages/Academy'))
const Testing = lazy(() => import('./pages/Testing'))

try {
  document.documentElement.dataset.theme = localStorage.getItem('theme') === 'dark' ? 'dark' : 'light'
} catch {
  /* storage blocked */
}

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider />
      <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
        <Suspense fallback={null}>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<Login />} />
            <Route element={<RequireLogin />}>
              <Route element={<AppShell />}>
                <Route path="/studio" element={<Studio />} />
                <Route path="/folder/:folderId" element={<Studio />} />
                <Route path="/studio/compare" element={<Compare />} />
                <Route path="/musicality" element={<Musicality />} />
                <Route path="/coach" element={<Coach />} />
                <Route path="/repertoire" element={<Repertoire />} />
                <Route path="/arena" element={<Arena />} />
                <Route path="/pulse" element={<Pulse />} />
                <Route path="/progress" element={<Progress />} />
                <Route path="/academy" element={<Academy />} />
                <Route element={<RequireAdmin />}>
                  <Route path="/control" element={<Control />} />
                  <Route path="/testing" element={<Testing />} />
                </Route>
              </Route>
            </Route>
            <Route path="/admin" element={<Navigate to="/control" replace />} />
            <Route path="/poc" element={<Navigate to="/control" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
