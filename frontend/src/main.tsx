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
                <Route element={<RequireAdmin />}>
                  <Route path="/control" element={<Control />} />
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
