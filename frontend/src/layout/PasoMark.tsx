// The PASO logo mark: two glowing footprints inside a ring, with a lit arc and a
// "satellite" dot that slowly orbits (still under prefers-reduced-motion).
// Colour follows var(--accent). Used by the sidebar, login and landing pages.
export function OrbitMark({ size = 26, className }: { size?: number; className?: string }) {
  return (
    <svg
      className={`orbit-mark${className ? ` ${className}` : ''}`}
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      aria-hidden="true"
    >
      <circle cx="24" cy="24" r="21" stroke="currentColor" strokeOpacity=".25" strokeWidth="1.2" />
      <g className="orbit-mark__orbit">
        <path d="M24 3a21 21 0 0 1 21 21" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        <circle cx="45" cy="24" r="2.4" fill="var(--orbit-dot, #fff)" />
      </g>
      <g
        transform="translate(11.2 11) scale(1.08)"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M13.73 2.1a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
        <path d="M17.64 13.37a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
      </g>
    </svg>
  )
}

export function PasoMark() {
  return (
    <span className="sidebar__mark" aria-hidden="true">
      <OrbitMark size={28} />
    </span>
  )
}
