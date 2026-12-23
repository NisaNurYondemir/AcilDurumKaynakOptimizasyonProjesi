import type { ReactNode } from 'react'
import { fmtClock } from '../playback'

export const SPEEDS = [10, 30, 60, 120, 300]

interface Props {
  time: number
  end: number
  playing: boolean
  speed: number
  onToggle: () => void
  onSeek: (t: number) => void
  onSpeed: (s: number) => void
  children?: ReactNode
}

export function Player({ time, end, playing, speed, onToggle, onSeek, onSpeed, children }: Props) {
  return (
    <div className="player">
      <button className="play" onClick={onToggle} aria-label={playing ? 'Duraklat' : 'Oynat'} title={playing ? 'Duraklat (boşluk)' : 'Oynat (boşluk)'}>
        {playing ? (
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
            <rect x="6" y="5" width="4" height="14" rx="1" />
            <rect x="14" y="5" width="4" height="14" rx="1" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
            <path d="M8 5.5v13a1 1 0 0 0 1.5.9l10-6.5a1 1 0 0 0 0-1.7l-10-6.5A1 1 0 0 0 8 5.5z" />
          </svg>
        )}
      </button>
      {children}
      <span className="clock">{fmtClock(time)}</span>
      <input
        type="range"
        className="scrub"
        min={0}
        max={end}
        step={1}
        value={Math.min(time, end)}
        onChange={(e) => onSeek(Number(e.target.value))}
        aria-label="Simülasyon zamanı"
      />
      <select className="speed" value={speed} onChange={(e) => onSpeed(Number(e.target.value))} aria-label="Oynatma hızı">
        {SPEEDS.map((s) => (
          <option key={s} value={s}>
            {s}×
          </option>
        ))}
      </select>
    </div>
  )
}
