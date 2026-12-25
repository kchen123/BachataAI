// A dancer in mid-move, drawn to match the lucide icon style (24px grid, 2px round strokes).
import type { SVGProps } from 'react'

export function DancerIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
      <circle cx="14" cy="3.5" r="2" />
      <path d="M13 7.5 10.5 14" />
      <path d="M4.5 9.5 12.5 8l4.5-3.5L19 2" />
      <path d="M10.5 14 7 21.5" />
      <path d="m10.5 14 5 2.5 1.5 5" />
    </svg>
  )
}
