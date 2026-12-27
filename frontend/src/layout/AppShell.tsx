// App frame: sidebar navigation, solid top bar, page area.
// Pages put their tabs into the top bar with <TopbarSlot>.
import { useQueryClient } from '@tanstack/react-query'
import {
  FlaskConical, GraduationCap, ListTodo, LogOut, Moon, Settings, Sun, UserRound,
} from 'lucide-react'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { NavLink, Outlet, useNavigate, useSearchParams } from 'react-router-dom'
import { logout, sessionKey, useSession } from '../api/auth'
import { Button } from '../ui'
import { AccountDialog } from './AccountDialog'
import { DancerIcon } from './DancerIcon'
import { PasoMark } from './PasoMark'
import { TodoDialog } from './TodoDialog'
import './shell.css'

type NavItem = { label: string; icon: ReactNode; to: string; admin?: boolean }

const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: 'Dance',
    items: [
      { label: 'Learn', icon: <GraduationCap />, to: '/learn' },
      { label: 'Media', icon: <DancerIcon />, to: '/files' },
    ],
  },
  {
    section: 'Admin',
    items: [
      { label: 'Control', icon: <Settings />, to: '/control', admin: true },
      { label: 'Testing', icon: <FlaskConical />, to: '/testing', admin: true },
    ],
  },
]

const read = (k: string) => {
  try {
    return localStorage.getItem(k)
  } catch {
    return null
  }
}
const write = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v)
  } catch {
    /* storage blocked */
  }
}

const SlotContext = createContext<HTMLElement | null>(null)

/** Renders its children into the top bar (page tabs, page-level controls). */
export function TopbarSlot({ children }: { children: ReactNode }) {
  const el = useContext(SlotContext)
  return el ? createPortal(children, el) : null
}

export function AppShell() {
  const [collapsed, setCollapsed] = useState(read('sidebar-collapsed') === '1')
  const [theme, setTheme] = useState(read('theme') === 'dark' ? 'dark' : 'light')
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const session = useSession()
  const isAdmin = !!session.data?.is_admin
  const [account, setAccount] = useState(false)
  const [todo, setTodo] = useState(false)
  const nav = NAV.map((g) => ({ ...g, items: g.items.filter((i) => !i.admin || isAdmin) })).filter((g) => g.items.length)
  // ?embed=1: page shown inside another page's frame, without sidebar and top bar
  const [params] = useSearchParams()
  const embed = params.has('embed')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    write('theme', theme)
  }, [theme])

  useEffect(() => write('sidebar-collapsed', collapsed ? '1' : '0'), [collapsed])

  async function signOut() {
    queryClient.setQueryData(sessionKey, await logout())
    navigate('/login')
  }

  if (embed) {
    return (
      <SlotContext.Provider value={null}>
        <main className="content content--embed">
          <Outlet />
        </main>
      </SlotContext.Provider>
    )
  }

  return (
    <div className={`shell${collapsed ? ' shell--collapsed' : ''}`}>
      <aside
        className="sidebar"
        title={collapsed ? 'Click empty space to expand' : 'Click empty space to collapse'}
        onClick={(e) => {
          // Links and buttons keep their own action; anywhere else toggles the sidebar
          if (!(e.target as HTMLElement).closest('a, button')) setCollapsed((c) => !c)
        }}
      >
        <div className="sidebar__brand">
          <NavLink to="/files" className="sidebar__logo">
            <PasoMark />
            <span className="sidebar__name">PASO</span>
          </NavLink>
        </div>
        <nav className="sidebar__nav">
          {nav.map((group) => (
            <div key={group.section} className="sidebar__group">
              <div className="sidebar__section">{group.section}</div>
              {group.items.map((item) => (
                <NavLink key={item.to} to={item.to} className="sidebar__link" title={item.label}>
                  {item.icon}
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar__slot" ref={setSlot} />
          <div className="topbar__actions">
            {isAdmin && (
              <Button variant="ghost" size="sm" icon={<ListTodo />} label="To-do" onClick={() => setTodo(true)} />
            )}
            <Button variant="ghost" size="sm" icon={<UserRound />} label="Account" onClick={() => setAccount(true)} />
            <Button
              variant="ghost"
              size="sm"
              icon={theme === 'dark' ? <Sun /> : <Moon />}
              label={theme === 'dark' ? 'Light mode' : 'Dark mode'}
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
            />
            <Button variant="ghost" size="sm" icon={<LogOut />} label="Sign out" onClick={signOut} />
          </div>
        </header>
        <SlotContext.Provider value={slot}>
          <main className="content">
            <Outlet />
          </main>
        </SlotContext.Provider>
      </div>
      {account && <AccountDialog onClose={() => setAccount(false)} />}
      {todo && <TodoDialog onClose={() => setTodo(false)} />}
    </div>
  )
}
