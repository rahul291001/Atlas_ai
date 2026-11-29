import { motion } from 'motion/react'
import clsx from 'clsx'

/**
 * The ATLAS "core": concentric rotating rings around a glowing nucleus.
 * state=thinking speeds everything up and pulses; offline desaturates.
 */
export function CoreOrb({ size = 160, state = 'idle' }: { size?: number; state?: 'idle' | 'thinking' | 'offline' }) {
  const thinking = state === 'thinking'
  const offline = state === 'offline'
  const s = size
  return (
    <div className={clsx('relative grid place-items-center', offline && 'grayscale opacity-60')} style={{ width: s, height: s }}>
      {/* pulse rings */}
      {[0, 0.8, 1.6].map((d) => (
        <span key={d}
          className="absolute rounded-full border border-cyan/40 animate-pulse-ring"
          style={{ width: s * 0.5, height: s * 0.5, animationDelay: `${d}s`, animationDuration: thinking ? '1.2s' : '2.4s' }} />
      ))}
      {/* outer dashed ring */}
      <motion.svg className="absolute inset-0" viewBox="0 0 100 100"
        animate={{ rotate: 360 }} transition={{ duration: thinking ? 6 : 30, repeat: Infinity, ease: 'linear' }}>
        <defs>
          <linearGradient id="orb-g1" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#22d3ee" />
            <stop offset="1" stopColor="#8b5cf6" />
          </linearGradient>
        </defs>
        <circle cx="50" cy="50" r="47" fill="none" stroke="url(#orb-g1)" strokeWidth="0.6" strokeDasharray="2 4" opacity="0.7" />
        <circle cx="50" cy="50" r="42" fill="none" stroke="url(#orb-g1)" strokeWidth="1.2" strokeDasharray="60 200" strokeLinecap="round" />
      </motion.svg>
      {/* middle counter ring */}
      <motion.svg className="absolute inset-[12%]" viewBox="0 0 100 100"
        animate={{ rotate: -360 }} transition={{ duration: thinking ? 4 : 22, repeat: Infinity, ease: 'linear' }}>
        <circle cx="50" cy="50" r="46" fill="none" stroke="#e879f9" strokeWidth="1" strokeDasharray="20 30 5 30" opacity="0.6" />
        {[0, 90, 180, 270].map((a) => (
          <circle key={a} cx={50 + 46 * Math.cos((a * Math.PI) / 180)} cy={50 + 46 * Math.sin((a * Math.PI) / 180)} r="1.8" fill="#7dd3fc" />
        ))}
      </motion.svg>
      {/* inner ring */}
      <motion.svg className="absolute inset-[26%]" viewBox="0 0 100 100"
        animate={{ rotate: 360 }} transition={{ duration: thinking ? 2.5 : 14, repeat: Infinity, ease: 'linear' }}>
        <circle cx="50" cy="50" r="45" fill="none" stroke="#22d3ee" strokeWidth="2" strokeDasharray="40 25" strokeLinecap="round" opacity="0.8" />
      </motion.svg>
      {/* nucleus */}
      <motion.div
        className="relative rounded-full"
        style={{
          width: s * 0.3, height: s * 0.3,
          background: 'radial-gradient(circle at 35% 30%, #e0f7ff 0%, #22d3ee 35%, #8b5cf6 75%, #3b0764 100%)',
          boxShadow: '0 0 40px 8px rgb(34 211 238 / 0.45), 0 0 90px 20px rgb(139 92 246 / 0.35)',
        }}
        animate={{ scale: thinking ? [1, 1.18, 1] : [1, 1.05, 1] }}
        transition={{ duration: thinking ? 0.9 : 3.2, repeat: Infinity, ease: 'easeInOut' }}
      />
    </div>
  )
}

/** Small animated logo mark for the sidebar. */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <motion.svg viewBox="0 0 64 64" className="absolute inset-0" animate={{ rotate: 360 }}
        transition={{ duration: 20, repeat: Infinity, ease: 'linear' }}>
        <defs>
          <linearGradient id="logo-g" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#22d3ee" />
            <stop offset="1" stopColor="#8b5cf6" />
          </linearGradient>
        </defs>
        <circle cx="32" cy="32" r="28" fill="none" stroke="url(#logo-g)" strokeWidth="2.5" strokeDasharray="110 66" strokeLinecap="round" />
      </motion.svg>
      <svg viewBox="0 0 64 64" className="relative" style={{ width: size * 0.62, height: size * 0.62 }}>
        <path d="M32 8 L52 54 H44 L32 25 L20 54 H12 Z" fill="url(#logo-g)" />
      </svg>
    </div>
  )
}
