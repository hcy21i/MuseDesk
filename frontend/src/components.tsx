import { useEffect, useId, useRef, type ReactNode } from 'react'

const MUSE_PATH =
  'M5.91 3.869C6.777 3.869 7.396 4.546 7.396 5.607 7.396 6.669 7.225 7.626 6.941 9.659 6.738 11.084 ' +
  '6.389 13.258 6.243 14.162 6.523 13.628 7.178 12.378 7.294 12.144 8.666 9.375 10.096 6.901 10.508 ' +
  '6.246 11.054 5.372 11.535 5.021 12.278 5.021 12.664 5.022 13.124 5.217 13.352 5.477 13.66 5.829 ' +
  '13.725 6.398 13.714 7.019 13.698 7.97 13.574 9.486 13.405 11.177 13.33 11.929 13.185 13.466 13.087 ' +
  '14.496 13.965 12.925 15.591 10.035 16.246 9.025 16.817 8.146 17.392 7.579 18.164 7.579 18.83 7.579 ' +
  '19.651 8.05 19.603 9.302 19.531 11.149 19.264 15.174 19.143 16.979 19.96 15.79 21.033 14.029 21.436 ' +
  '13.367 21.842 12.698 22.26 12.157 22.894 12.139 23.544 12.12 23.979 12.562 23.999 13.244 24.019 ' +
  '13.927 23.612 14.694 23.072 15.565 22.486 16.511 21.831 17.523 21.033 18.468 20.236 19.413 19.502 ' +
  '20.131 18.384 20.131 17.382 20.131 16.677 19.465 16.628 18.246 16.602 17.607 16.723 16.234 16.814 ' +
  '15.16 16.92 13.917 17.048 12.717 17.137 11.923 16.256 13.535 14.402 16.912 13.568 18.23 12.752 19.52 ' +
  '12.355 19.974 11.493 19.975 10.631 19.975 10.253 19.354 10.241 18.42 10.227 17.407 10.988 11.324 ' +
  '11.246 9.297 10.828 10.191 9.801 12.385 9.157 13.69 8.534 14.953 7.489 17.135 6.73 18.393 6.184 ' +
  '19.298 5.57 19.975 4.66 19.975 3.75 19.975 3.236 19.363 3.236 18.379 3.236 17.395 3.521 15.756 ' +
  '3.827 13.723 3.98 12.739 4.155 11.667 4.352 10.53 4.496 9.708 4.746 8.26 4.9 7.371 4.2 8.461 2.941 ' +
  '10.423 2.558 11.014 2.131 11.671 1.749 12.15 1.115 12.15 0.416 12.15 0 11.605 0 10.971 0 10.337 ' +
  '0.322 9.848 0.846 8.988 1.518 7.883 2.726 6.377 3.388 5.586 4.168 4.654 4.947 3.869 5.91 3.869Z'

export function MuseIcon({ size = 20, variant = 'color' }: { size?: number; variant?: 'color' | 'mono' }) {
  const gid = useId()
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      {variant === 'color' && (
        <defs>
          <linearGradient id={gid} x1="31.979" y1="26.171" x2="5.981" y2="-3.014" gradientUnits="userSpaceOnUse">
            <stop offset=".255" stopColor="#0082FB" />
            <stop offset=".697" stopColor="#0064E0" />
            <stop offset="1" stopColor="#0040DC" />
          </linearGradient>
        </defs>
      )}
      <path d={MUSE_PATH} fill={variant === 'color' ? `url(#${gid})` : 'currentColor'} />
    </svg>
  )
}

export function MuseDeskMark({ size = 36 }: { size?: number }) {
  const uid = useId()
  const bgId = `${uid}-bg`
  const cardId = `${uid}-card`
  const museId = `${uid}-muse`
  return (
    <svg width={size} height={size} viewBox="0 0 128 128" fill="none" aria-hidden="true" className="brand-svg">
      <defs>
        <linearGradient id={bgId} x1="8" y1="6" x2="120" y2="122" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#0F1B4C" />
          <stop offset=".52" stopColor="#1B4BE4" />
          <stop offset="1" stopColor="#0088FF" />
        </linearGradient>
        <linearGradient id={cardId} x1="64" y1="35" x2="64" y2="112" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#FFFFFF" />
          <stop offset="1" stopColor="#EDF3FF" />
        </linearGradient>
        <linearGradient id={museId} x1="31.979" y1="26.171" x2="5.981" y2="-3.014" gradientUnits="userSpaceOnUse">
          <stop offset=".255" stopColor="#0082FB" />
          <stop offset=".697" stopColor="#0064E0" />
          <stop offset="1" stopColor="#0040DC" />
        </linearGradient>
      </defs>
      <rect x="6" y="6" width="116" height="116" rx="28" fill={`url(#${bgId})`} />
      <rect x="7" y="7" width="114" height="114" rx="27" stroke="#FFFFFF" strokeOpacity=".22" strokeWidth="2" />
      <rect x="24" y="18" width="80" height="26" rx="10" fill="#FFFFFF" fillOpacity=".22" />
      <rect x="18" y="26" width="92" height="30" rx="13" fill="#FFFFFF" fillOpacity=".34" />
      <rect x="14" y="38" width="100" height="76" rx="18" fill="#081236" fillOpacity=".22" />
      <rect x="14" y="35" width="100" height="77" rx="18" fill={`url(#${cardId})`} />
      <g transform="translate(32.2 42.7) scale(2.65)">
        <path d={MUSE_PATH} fill={`url(#${museId})`} />
      </g>
      <circle cx="98" cy="48" r="8.5" fill="#FFFFFF" />
      <circle cx="98" cy="48" r="5.5" fill="#10B981" />
    </svg>
  )
}

export function QuotaBar({ value, compact = false, showHeader = true, label, detail, variant = 'weekly' }: {
  value: number; compact?: boolean; showHeader?: boolean; label?: string; detail?: string; variant?: 'weekly' | 'extra' | 'history'
}) {
  const pct = Math.max(0, Math.min(100, value))
  const tone = variant === 'history' ? 'history' : pct >= 85 ? 'danger' : pct >= 60 ? 'warn' : variant === 'extra' ? 'extra' : 'online'
  const barLabel = label ?? (variant === 'extra' ? '额外额度' : '已用周额度')
  return (
    <div className={compact ? 'quota-meter compact' : 'quota-meter'}>
      {showHeader && <div className="quota-meter-head">
        <span>
          {variant === 'extra'
            ? `${barLabel}${detail ? ` · ${detail}` : ` · 剩 ${Math.round(Math.max(0, 100 - pct))}%`}`
            : `${label ?? '周额度'} · 剩 ${Math.round(Math.max(0, 100 - pct))}%`}
        </span>
        <strong>{variant === 'history' ? (detail ?? '历史记录') : `已用 ${value}%`}</strong>
      </div>}
      <div className="quota-bar" role="progressbar" aria-label={barLabel} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`quota-bar-fill ${tone}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export function Empty({ icon, title, text, action }: { icon: ReactNode; title: string; text: string; action?: ReactNode }) {
  return <section className="empty surface"><div className="empty-mark">{icon}</div><h2>{title}</h2><p>{text}</p>{action}</section>
}

export function Modal({ children, onClose, wide = false }: { children: ReactNode; onClose: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog ref={ref} className={wide ? 'modal-wide' : undefined} aria-labelledby="dialog-title"
    onCancel={event => { event.preventDefault(); onClose() }}>{children}</dialog>
}
