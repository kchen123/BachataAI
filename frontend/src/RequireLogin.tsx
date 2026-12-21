import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useSession } from './api/auth'

export function RequireLogin() {
  const session = useSession()
  const location = useLocation()
  if (session.isPending) return null
  if (!session.data?.logged_in) {
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />
  }
  return <Outlet />
}

/** Admin-only pages: everyone else goes back to the Studio. */
export function RequireAdmin() {
  const session = useSession()
  if (session.isPending) return null
  return session.data?.is_admin ? <Outlet /> : <Navigate to="/studio" replace />
}
