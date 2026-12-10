import { useEffect, useState } from 'react'
import { useReducedMotion } from 'framer-motion'

export default function AnimatedNumber({ value = 0, suffix = '', decimals = 0 }) {
  const reduceMotion = useReducedMotion()
  const target = Number(value) || 0
  const [shown, setShown] = useState(target)

  useEffect(() => {
    if (reduceMotion) {
      setShown(target)
      return
    }
    const start = performance.now()
    const from = shown
    let frame
    const tick = now => {
      const progress = Math.min((now - start) / 600, 1)
      const eased = 1 - (1 - progress) ** 3
      setShown(from + (target - from) * eased)
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target, reduceMotion])

  return <span>{shown.toLocaleString('es-CO', { maximumFractionDigits: decimals, minimumFractionDigits: decimals })}{suffix}</span>
}
