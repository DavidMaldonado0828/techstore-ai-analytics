import { useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { Clock3, CornerDownLeft, Search, Sparkles, X } from 'lucide-react'
import { suggestions } from '../services/api.js'

export default function CommandPalette({ history, onQuery, onRestore, onClose }) {
  const [term, setTerm] = useState('')
  const [selected, setSelected] = useState(0)
  const inputRef = useRef(null)
  const graphTypes = ['Gráfica de barras · ranking','Gráfica de línea · tendencia','Gráfica de torta · participación','Dispersión · relación entre métricas','Histograma · distribución']
  const items = useMemo(() => [
    ...suggestions.map(question => ({ kind: 'suggestion', question })),
    ...history.map(item => ({ kind: 'history', question: item.question, item })),
  ].filter(item => item.question.toLocaleLowerCase('es').includes(term.toLocaleLowerCase('es'))), [history, term])

  const choose = item => {
    if (!item) return
    onClose()
    if (item.kind === 'history') onRestore(item.item)
    else onQuery(item.question)
  }

  return <motion.div className="command-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={event => event.target === event.currentTarget && onClose()}>
    <motion.section className="command-palette" role="dialog" aria-modal="true" aria-label="Búsqueda rápida" initial={{ opacity: 0, y: -12, scale: .98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -8, scale: .98 }} transition={{ duration: .18 }}>
      <div className="command-search"><Search size={17}/><input ref={inputRef} autoFocus value={term} onChange={event => { setTerm(event.target.value); setSelected(0) }} onKeyDown={event => {
        if (event.key === 'ArrowDown') { event.preventDefault(); setSelected(current => Math.min(current + 1, items.length - 1)) }
        if (event.key === 'ArrowUp') { event.preventDefault(); setSelected(current => Math.max(current - 1, 0)) }
        if (event.key === 'Enter') choose(items[selected])
        if (event.key === 'Escape') onClose()
      }} placeholder="Busca una pregunta o consulta guardada…"/><kbd>ESC</kbd><button onClick={onClose} aria-label="Cerrar búsqueda"><X size={16}/></button></div>
      <div className="command-caption">{term ? `${items.length} resultados` : 'SUGERENCIAS E HISTORIAL'}</div>
      <div className="command-results">{items.length ? items.slice(0, 12).map((item,index) => <button key={`${item.kind}-${item.question}-${index}`} className={selected === index ? 'selected' : ''} onMouseEnter={() => setSelected(index)} onClick={() => choose(item)}><span className={`command-result-icon ${item.kind}`}>{item.kind === 'history' ? <Clock3 size={15}/> : <Sparkles size={15}/>}</span><span>{item.question}<small>{item.kind === 'history' ? new Date(item.item.createdAt || item.item.id).toLocaleString('es-CO', { dateStyle:'medium', timeStyle:'short' }) : graphTypes[suggestions.indexOf(item.question)] || 'Pregunta sugerida · TechStore Gold'}</small></span><CornerDownLeft size={13}/></button>) : <p className="command-empty">Sin coincidencias. Prueba otra palabra.</p>}</div>
      <div className="command-footer"><span><kbd>↑</kbd><kbd>↓</kbd> navegar</span><span><kbd>↵</kbd> abrir</span><span><kbd>ESC</kbd> cerrar</span></div>
    </motion.section>
  </motion.div>
}
