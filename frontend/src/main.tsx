import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell } from './layout/AppShell'
import { RequireAdmin, RequireLogin } from './RequireLogin'
import { Login } from './pages/Login'
import { ToLearn } from './pages/Learn'
import { ToastProvider } from './ui'
import './styles/base.css'

// Each page is its own chunk and its own folder under pages/.
const Landing = lazy(() => import('./pages/Landing'))
const Studio = lazy(() => import('./pages/Studio'))
const Control = lazy(() => import('./pages/Control'))
const Compare = lazy(() => import('./pages/Compare'))
const Learn = lazy(() => import('./pages/Learn'))
const Testing = lazy(() => import('./pages/Testing'))

/** Old /studio, /dance-drive and /d-drive links (bookmarks, ?open= deep links) land on Media with their query kept. */
function ToMedia() {
  const { search, hash } = useLocation()
  return <Navigate to={`/files${search}${hash}`} replace />
}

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
                <Route path="/files" element={<Studio />} />
                <Route path="/studio" element={<ToMedia />} />
                <Route path="/dance-drive" element={<ToMedia />} />
                <Route path="/d-drive" element={<ToMedia />} />
                <Route path="/folder/:folderId" element={<Studio />} />
                <Route path="/studio/compare" element={<Compare />} />
                <Route path="/learn" element={<Learn />} />
                <Route path="/learn/:section" element={<Learn />} />
                <Route path="/musicality" element={<ToLearn section="musicality" />} />
                <Route path="/coach" element={<ToLearn section="coach" />} />
                <Route path="/repertoire" element={<ToLearn section="repertoire" />} />
                <Route path="/arena" element={<ToLearn section="arena" />} />
                <Route path="/pulse" element={<ToLearn section="pulse" />} />
                <Route path="/progress" element={<ToLearn section="progress" />} />
                <Route path="/academy" element={<ToLearn section="academy" />} />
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
