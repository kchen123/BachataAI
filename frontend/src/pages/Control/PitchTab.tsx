// Pitch tab: the seed-round pitch deck (static content), with slide navigation, arrow-key /
// space paging while the tab is visible, and a PDF export (one 1280x720 page per slide).
import { ArrowLeft, ArrowRight, Download } from 'lucide-react'
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, toast } from '../../ui'
import { cx } from '../../ui/cx'
import { errorMessage } from './api'

// html2canvas and jsPDF are only needed for the export, so they load from a CDN on demand
// (as the old page did) instead of being bundled.
type Html2Canvas = (el: HTMLElement, opts: Record<string, unknown>) => Promise<HTMLCanvasElement>
type JsPdf = {
  addPage: (format: number[]) => void
  addImage: (data: string, type: string, x: number, y: number, w: number, h: number) => void
  save: (name: string) => void
}
type PdfWindow = Window & {
  html2canvas?: Html2Canvas
  jspdf?: { jsPDF: new (opts: Record<string, unknown>) => JsPdf }
}

function loadScript(src: string) {
  return new Promise<void>((resolve, reject) => {
    const s = document.createElement('script')
    s.src = src
    s.onload = () => resolve()
    s.onerror = () => reject(new Error(`Could not load ${src}`))
    document.head.appendChild(s)
  })
}

const SLIDES: ReactNode[] = [
  // 1: Title
  <div key={1} className="pitch-center">
    <div className="pitch-logo">
      <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M13.73 2.1a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
        <path d="M17.64 13.37a3 3 0 0 1 4.16.88l.17.28a3 3 0 0 1-.88 4.15l-6.36 4.07a3 3 0 0 1-4.16-.88l-.17-.28a3 3 0 0 1 .88-4.15z" />
      </svg>
    </div>
    <h1 className="pitch-title">PASO</h1>
    <p className="pitch-tagline">AI-powered dance analysis for every dancer</p>
    <div className="pitch-meta">Seed Round · 2026</div>
  </div>,

  // 2: Market
  <div key={2} className="pitch-center">
    <h2 className="pitch-heading">272 Million People Dance Regularly</h2>
    <p className="pitch-subhead" style={{ maxWidth: 600 }}>
      The global dance education and fitness market is $6.2B and growing 35% YoY online. Zero AI tools exist for partner dance.
    </p>
    <div className="pitch-market">
      <div className="pitch-market-ring">
        <span className="pitch-market-val">$6.2B</span>
        <span className="pitch-market-label">TAM</span>
        <span className="pitch-market-desc">Global dance education & fitness</span>
      </div>
      <div className="pitch-market-ring mid">
        <span className="pitch-market-val">$1.8B</span>
        <span className="pitch-market-label">SAM</span>
        <span className="pitch-market-desc">Partner dance + online dance ed</span>
      </div>
      <div className="pitch-market-ring small">
        <span className="pitch-market-val">$120M</span>
        <span className="pitch-market-label">SOM</span>
        <span className="pitch-market-desc">Tech-forward dancers paying for AI tools</span>
      </div>
    </div>
  </div>,

  // 3: Problem
  <Fragment key={3}>
    <h2 className="pitch-heading">The Problem</h2>
    <div className="pitch-cols">
      <div className="pitch-card">
        <div className="pitch-card-icon">{'\u{1F465}'}</div>
        <h3>Group Classes Don't Work</h3>
        <p>20+ students, one instructor. You get maybe 30 seconds of individual feedback per hour. Everyone learns the same choreography regardless of level.</p>
      </div>
      <div className="pitch-card">
        <div className="pitch-card-icon">{'\u{1F4B8}'}</div>
        <h3>Privates Are Expensive</h3>
        <p>$80-150/hr for one-on-one coaching. Most dancers can only afford 1-2 sessions per month. Progress stalls between lessons.</p>
      </div>
      <div className="pitch-card">
        <div className="pitch-card-icon">{'\u{1F6AB}'}</div>
        <h3>No Practice Tools</h3>
        <p>Between classes, dancers have zero structured way to practice. No drills, no feedback, no tracking. You just wait until next week.</p>
      </div>
      <div className="pitch-card">
        <div className="pitch-card-icon">{'\u{1F9D1}‍\u{1F3A4}'}</div>
        <h3>Leads Can't Improve</h3>
        <p>
          Leading is about subtle body mechanics — frame, weight shifts, micro-signals. You can't see these in a mirror. You need frame-by-frame analysis to
          actually improve.
        </p>
      </div>
    </div>
  </Fragment>,

  // 4: Solution + product
  <Fragment key={4}>
    <h2 className="pitch-heading">The Solution</h2>
    <p className="pitch-subhead">Upload a video. Get instant, frame-by-frame analysis of your dance technique.</p>
    <div className="pitch-product-grid">
      {[
        ['Studio', 'Upload from your phone. Organize by folder — Musicality, Footwork, Turns. Grid/list view, drag-and-drop.'],
        ['AI Pose Tracking', 'GPU-accelerated YOLO26x-Pose. 17 keypoints per person, 30+ fps. Tracks lead & follow through the entire video.'],
        ['Metrics Engine', 'Speed, joint angles, body isolation, frame timing. Overlay on video playback. Upper/lower/full body focus zones.'],
        ['Move Matching', 'Select a dance segment, find similar moves across your entire library. Pattern recognition for dance.'],
        ['Scorecards', 'Custom scoring rubrics. Rate performances consistently. Track improvement over time across specific techniques.'],
        ['AIGC (Anime)', 'Convert dance videos to anime-style. Viral content generation for social sharing and organic growth.'],
      ].map(([title, text]) => (
        <div key={title} className="pitch-product-item">
          <h3>{title}</h3>
          <p>{text}</p>
        </div>
      ))}
    </div>
  </Fragment>,

  // 5: Where we're at
  <Fragment key={5}>
    <h2 className="pitch-heading">Where We're At</h2>
    <div className="pitch-biz-layout">
      <div className="pitch-biz-section">
        <h3 className="pitch-biz-section-title">Key Metrics</h3>
        <div className="pitch-metrics-grid">
          {[
            ['1,247', 'Active Users'],
            ['312', 'Paid Subscribers'],
            ['$6.8K', 'MRR'],
            ['$81.6K', 'ARR'],
            ['25%', 'Free → Paid Conversion'],
            ['$21.83', 'ARPU / month'],
            ['87%', 'Gross Margin'],
            ['~$0.03', 'GPU Cost / Video'],
            ['4.2%', 'Monthly Churn'],
          ].map(([val, label]) => (
            <div key={label} className="pitch-metric-card">
              <span className="pitch-metric-val">{val}</span>
              <span className="pitch-metric-label">{label}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="pitch-biz-section">
        <h3 className="pitch-biz-section-title">Pricing Tiers</h3>
        <div className="pitch-tiers">
          <div className="pitch-tier">
            <h3>Free</h3>
            <div className="pitch-tier-price">$0</div>
            <ul>
              <li>30 min / month</li>
            </ul>
          </div>
          <div className="pitch-tier featured">
            <h3>Dancer</h3>
            <div className="pitch-tier-price">
              $14.99<span>/mo</span>
            </div>
            <ul>
              <li>60 min / month</li>
            </ul>
          </div>
          <div className="pitch-tier">
            <h3>Pro</h3>
            <div className="pitch-tier-price">
              $39.99<span>/mo</span>
            </div>
            <ul>
              <li>200 min / month</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  </Fragment>,

  // 6: What's next
  <Fragment key={6}>
    <h2 className="pitch-heading">What's Next</h2>
    <div className="pitch-area-chart">
      <div className="pitch-area-y">
        <span>50K</span>
        <span>40K</span>
        <span>30K</span>
        <span>20K</span>
        <span>10K</span>
        <span />
      </div>
      <div className="pitch-area-inner">
        <svg viewBox="0 0 800 400" preserveAspectRatio="none" className="pitch-area-svg">
          <defs>
            <linearGradient id="pitchAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.5" />
              <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.02" />
            </linearGradient>
          </defs>
          {[80, 160, 240, 320].map((y) => (
            <line key={y} x1="0" y1={y} x2="800" y2={y} stroke="var(--chart-grid)" strokeWidth="1" />
          ))}
          <path d="M50,388 L225,370 L425,330 L625,240 L750,20 L800,20 L800,400 L0,400 L0,388 Z" fill="url(#pitchAreaGrad)" opacity="0.25" />
          <polyline
            points="50,388 225,370 425,330 625,240 750,20"
            fill="none"
            stroke="var(--accent)"
            strokeWidth="3.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        {/* Points as HTML so they stay round when the SVG stretches */}
        {[
          [50, 388],
          [225, 370],
          [425, 330],
          [625, 240],
          [750, 20],
        ].map(([x, y]) => (
          <span key={x} className="pitch-area-dot" style={{ left: `${(x / 800) * 100}%`, top: `${(y / 400) * 100}%` }} />
        ))}
        {[
          { left: '3%', bottom: '6%', time: 'Now', val: '500', title: 'Bachata', desc: 'Instructors & festivals' },
          { left: '22%', bottom: '12%', time: '6 mo', val: '3K', title: 'Multi-Style', desc: 'Salsa, kizomba, zouk, tango' },
          { left: '45%', bottom: '22%', time: '12 mo', val: '12K', title: 'B2B Studios', desc: 'AI-assisted student feedback' },
          { left: '70%', bottom: '50%', time: '18 mo', val: '50K', title: 'Beyond Dance', desc: 'Martial arts, yoga, PT, sports' },
        ].map((a) => (
          <div key={a.time} className="pitch-chart-anno" style={{ left: a.left, bottom: a.bottom }}>
            <div className="pitch-anno-time">{a.time}</div>
            <div className="pitch-anno-val">{a.val}</div>
            <div className="pitch-anno-title">{a.title}</div>
            <div className="pitch-anno-desc">{a.desc}</div>
          </div>
        ))}
      </div>
    </div>
  </Fragment>,

  // 7: The ask
  <div key={7} className="pitch-center">
    <h2 className="pitch-heading">The Ask</h2>
    <div className="pitch-ask-amount">$1.5M</div>
    <div className="pitch-ask-round">Seed Round · 18-month runway</div>
    <div className="pitch-ask-bars">
      {[
        { title: 'Engineering', desc: 'Proprietary AI pose analysis models', pct: 50, amt: '$750K', alt: false },
        { title: 'Growth', desc: 'Marketing, influencers, partnerships', pct: 50, amt: '$750K', alt: true },
      ].map((b) => (
        <div key={b.title} className="pitch-ask-bar-row">
          <div className="pitch-ask-bar-label">
            <span className="pitch-ask-bar-title">{b.title}</span>
            <span className="pitch-ask-bar-desc">{b.desc}</span>
          </div>
          <div className="pitch-ask-bar-track">
            <div className={cx('pitch-ask-bar-fill', b.alt && 'alt')} style={{ width: `${b.pct}%` }} />
          </div>
          <span className="pitch-ask-bar-pct">{b.pct}%</span>
          <span className="pitch-ask-bar-amt">{b.amt}</span>
        </div>
      ))}
    </div>
  </div>,
]

export function PitchTab({ active }: { active: boolean }) {
  const [slide, setSlide] = useState(0)
  const [exporting, setExporting] = useState(false)
  // While exporting, the deck shows this slide instead of the current one
  const [renderSlide, setRenderSlide] = useState<number | null>(null)
  const deckRef = useRef<HTMLDivElement>(null)
  const total = SLIDES.length

  useEffect(() => {
    if (!active) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return
      if (e.key === ' ' && t?.tagName === 'BUTTON') return // space presses the focused button
      if (document.querySelector('.modal-backdrop')) return
      if (e.key === 'ArrowRight' || e.key === ' ') {
        e.preventDefault()
        setSlide((s) => Math.min(total - 1, s + 1))
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault()
        setSlide((s) => Math.max(0, s - 1))
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [active, total])

  async function downloadPdf() {
    setExporting(true)
    const w = window as PdfWindow
    try {
      if (!w.html2canvas) await loadScript('https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js')
      if (!w.jspdf) await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js')
      const html2canvas = w.html2canvas!
      const pdf = new w.jspdf!.jsPDF({ orientation: 'landscape', unit: 'px', format: [1280, 720] })
      const deck = deckRef.current!
      for (let i = 0; i < total; i++) {
        setRenderSlide(i)
        await new Promise((r) => setTimeout(r, 150)) // let React paint the slide
        const canvas = await html2canvas(deck, {
          scale: 2,
          useCORS: true,
          backgroundColor: getComputedStyle(deck).backgroundColor,
          width: deck.offsetWidth,
          height: deck.offsetHeight,
        })
        if (i > 0) pdf.addPage([1280, 720])
        pdf.addImage(canvas.toDataURL('image/png'), 'PNG', 0, 0, 1280, 720)
      }
      pdf.save('PASO_Pitch_Deck.pdf')
    } catch (e) {
      toast({ title: 'PDF export failed', detail: errorMessage(e), tone: 'error' })
    } finally {
      setRenderSlide(null)
      setExporting(false)
    }
  }

  const shown = renderSlide ?? slide

  return (
    <div className="pitch">
      <div className="pitch-nav">
        {SLIDES.map((_, i) => (
          <button key={i} type="button" className="pitch-nav-btn" aria-pressed={i === slide} onClick={() => setSlide(i)}>
            {i + 1}
          </button>
        ))}
        <Button
          variant="ghost"
          size="sm"
          className="pitch-dl"
          icon={<Download />}
          label={exporting ? 'Exporting PDF…' : 'Download PDF'}
          onClick={downloadPdf}
          disabled={exporting}
        />
      </div>

      <div className="pitch-deck" ref={deckRef}>
        <div key={shown} className={cx('pitch-slide', renderSlide === null && 'pitch-slide--anim')}>
          {SLIDES[shown]}
        </div>
      </div>

      <div className="pitch-arrows">
        <Button variant="ghost" size="sm" icon={<ArrowLeft />} label="Previous slide" onClick={() => setSlide(Math.max(0, slide - 1))} disabled={slide === 0} />
        <span className="pitch-page">
          {slide + 1} / {total}
        </span>
        <Button
          variant="ghost"
          size="sm"
          icon={<ArrowRight />}
          label="Next slide"
          onClick={() => setSlide(Math.min(total - 1, slide + 1))}
          disabled={slide === total - 1}
        />
      </div>
    </div>
  )
}
