// Decorative pieces of the landing page: drifting orbs + rising particles, scroll reveal,
// and the 3D tilt on cards. All of it is skipped or stilled under prefers-reduced-motion.
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { cx } from '../../ui/cx'

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** The PASO mark (two footprints), sized freely; PasoMark is fixed to the sidebar size. */
export function FootMark({ size, strokeWidth, className }: { size: number; strokeWidth: number; className?: string }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M13.73 2.1a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
      <path d="M17.64 13.37a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
    </svg>
  )
}

type Particle = { left: number; duration: number; delay: number; size: number }

function makeParticles(n: number): Particle[] {
  return Array.from({ length: n }, () => ({
    left: Math.random() * 100,
    duration: 7 + Math.random() * 12,
    delay: Math.random() * 14,
    size: 2 + Math.random() * 5,
  }))
}

/** Fixed, non-interactive background layer behind all content. */
export function Backdrop() {
  const [particles] = useState(() => makeParticles(30))
  return (
    <div className="landing__backdrop" aria-hidden="true">
      <div className="landing__caustics" />
      {[1, 2, 3, 4, 5].map((i) => (
        <div key={i} className={`landing__orb landing__orb--${i}`} />
      ))}
      {particles.map((p, i) => (
        <span
          key={i}
          className="landing__particle"
          style={{
            left: `${p.left}%`,
            width: p.size,
            height: p.size,
            animationDuration: `${p.duration}s`,
            animationDelay: `${p.delay}s`,
          }}
        />
      ))}
    </div>
  )
}

/** Fades and lifts its content in the first time it scrolls into view. */
export function Reveal({ className, children }: { className?: string; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null)
  const [visible, setVisible] = useState(() => reducedMotion() || typeof IntersectionObserver === 'undefined')

  useEffect(() => {
    const el = ref.current
    if (visible || !el) return
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true)
          io.disconnect()
        }
      },
      { threshold: 0.12 },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [visible])

  return (
    <section ref={ref} className={cx('landing__reveal', visible && 'is-visible', className)}>
      {children}
    </section>
  )
}

/** Card that tilts toward the pointer (mouse only; touch and reduced motion get a flat card). */
export function TiltCard({ className, children }: { className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)

  function onMove(e: MouseEvent<HTMLDivElement>) {
    const card = ref.current
    if (!card || reducedMotion()) return
    const rect = card.getBoundingClientRect()
    const x = (e.clientX - rect.left) / rect.width - 0.5
    const y = (e.clientY - rect.top) / rect.height - 0.5
    card.style.transform = `perspective(600px) rotateY(${x * 8}deg) rotateX(${-y * 8}deg) translateY(-6px) scale(1.02)`
    card.style.setProperty('--glare-x', `${(x + 0.5) * 100}%`)
    card.style.setProperty('--glare-y', `${(y + 0.5) * 100}%`)
  }

  function onLeave() {
    const card = ref.current
    if (!card) return
    card.style.transform = ''
    card.style.removeProperty('--glare-x')
    card.style.removeProperty('--glare-y')
  }

  return (
    <div ref={ref} className={cx('landing__card', className)} onMouseMove={onMove} onMouseLeave={onLeave}>
      {children}
    </div>
  )
}
