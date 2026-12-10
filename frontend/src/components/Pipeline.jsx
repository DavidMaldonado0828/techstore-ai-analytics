import { motion } from 'framer-motion'
import { Activity, BrainCircuit, Check, Database, Search, Sparkles } from 'lucide-react'

const stages = [
  { icon: Search, label: 'RAG · pgvector', detail: 'Búsqueda semántica' },
  { icon: BrainCircuit, label: 'SQL Agent', detail: 'Razonamiento con herramientas' },
  { icon: Database, label: 'sqlglot + Neon', detail: 'Validación · gold' },
  { icon: Sparkles, label: 'Response Analyzer', detail: 'Hallazgos y visualización' },
]

export default function Pipeline({ active = false, stage = 0 }) {
  return <div className={`pipeline ${active ? 'pipeline-active' : 'pipeline-finished'}`} aria-label={active ? 'Consulta en proceso' : 'Etapas completadas'}>
    {stages.map((item, index) => {
      const Icon = item.icon
      const done = !active || index < stage
      const current = active && index === stage
      return <motion.div key={item.label} className={`pipeline-step ${done ? 'done' : ''} ${current ? 'current' : ''}`} animate={current ? { opacity: [0.62, 1, 0.62] } : { opacity: done ? 1 : 0.48 }} transition={{ repeat: current ? Infinity : 0, duration: 1.55 }}>
        <span className="pipeline-icon">{done ? <Check size={15}/> : <Icon size={15} />}</span><span><b>{item.label}</b><small>{item.detail}</small></span>{index < stages.length - 1 && <span className={`pipeline-link ${done ? 'done' : ''}`}><motion.i animate={current ? { x: ['-20%', '120%'] } : { x: done ? '100%' : '-20%' }} transition={{ repeat: current ? Infinity : 0, duration: 1.15, ease: 'linear' }}/></span>}
      </motion.div>
    })}
    {active && <div className="pipeline-live"><Activity size={14} /> Procesando tu consulta</div>}
  </div>
}
