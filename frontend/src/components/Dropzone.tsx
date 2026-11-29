import clsx from 'clsx'
import { motion } from 'motion/react'
import { UploadCloud } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { Spinner } from './ui'

/** Drag-and-drop / click file picker. Calls onFile for each selected file. */
export function Dropzone({ accept, onFile, busy, title, hint, multiple }: {
  accept: string; onFile: (f: File) => Promise<void> | void; busy?: boolean; title: ReactNode; hint?: ReactNode; multiple?: boolean
}) {
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const handle = async (files: FileList | null) => {
    if (!files) return
    for (const f of Array.from(files)) await onFile(f)
    if (input.current) input.current.value = ''
  }
  return (
    <motion.div
      onDragOver={(e) => { e.preventDefault(); setOver(true) }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); handle(e.dataTransfer.files) }}
      onClick={() => !busy && input.current?.click()}
      animate={{ scale: over ? 1.015 : 1 }}
      className={clsx('relative flex cursor-pointer flex-col items-center justify-center gap-2 overflow-hidden rounded-2xl border border-dashed px-6 py-8 text-center transition-colors',
        over ? 'border-cyan bg-cyan/10' : 'border-line-strong bg-white/[0.015] hover:border-cyan/50 hover:bg-cyan/[0.04]')}>
      {over && <div className="shimmer absolute inset-0" />}
      <div className="relative grid h-12 w-12 place-items-center rounded-2xl border border-cyan/30 bg-cyan/10 text-cyan">
        {busy ? <Spinner /> : <UploadCloud className="h-6 w-6 animate-float" />}
      </div>
      <div className="relative font-medium text-ink">{busy ? 'Processing…' : title}</div>
      {hint && <div className="relative text-xs text-faint">{hint}</div>}
      <input ref={input} type="file" accept={accept} multiple={multiple} className="hidden" onChange={(e) => handle(e.target.files)} />
    </motion.div>
  )
}
