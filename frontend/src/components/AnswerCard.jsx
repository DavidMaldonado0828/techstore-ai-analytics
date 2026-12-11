import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { AnimatePresence, motion } from 'framer-motion'
import { AlertCircle, ArrowRight, Bot, Check, ChevronDown, CircleHelp, Code2, Copy, Database, Gauge, Layers3, List, ScanSearch, Search, ShieldCheck, Sparkles, Waypoints } from 'lucide-react'
import Pipeline from './Pipeline.jsx'
import { DataView } from './DataView.jsx'
import AnimatedNumber from './AnimatedNumber.jsx'
import { extractTokenUsage } from '../services/tokenUsage.js'

function HighlightedSql({ sql }) {
  const pattern = /--[^\n]*|'(?:''|[^'])*'|"(?:""|[^"])*"|\b(?:SELECT|WITH|AS|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|ON|GROUP|BY|ORDER|HAVING|LIMIT|OFFSET|UNION|ALL|DISTINCT|CASE|WHEN|THEN|ELSE|END|AND|OR|NOT|NULL|IS|IN|BETWEEN|DESC|ASC|COUNT|SUM|AVG|MIN|MAX|COALESCE|FILTER|OVER|PARTITION|DATE_TRUNC)\b|\b\d+(?:\.\d+)?\b/gi
  const pieces = []
  let cursor = 0
  for (const match of sql.matchAll(pattern)) {
    const index = match.index
    if (index > cursor) pieces.push(sql.slice(cursor, index))
    const token = match[0]
    const kind = token.startsWith('--') ? 'sql-comment' : token.startsWith("'") || token.startsWith('"') ? 'sql-string' : /^\d/.test(token) ? 'sql-number' : 'sql-keyword'
    pieces.push(<span className={kind} key={`${index}-${token}`}>{token}</span>)
    cursor = index + token.length
  }
  if (cursor < sql.length) pieces.push(sql.slice(cursor))
  return <>{pieces}</>
}

function MetricStrip({ metrics }) {
  if (!metrics) return null
  const tokens = extractTokenUsage(metrics)
  const format = value => value == null ? '—' : <AnimatedNumber value={value}/>
  return <details className="panel telemetry"><summary><span><Gauge size={16} /> Telemetría de la consulta</span><span className="telemetry-token-preview"><span><small>IN</small><b>{tokens.partial && tokens.input !== null ? '≈ ' : ''}{tokens.input?.toLocaleString('es-CO') ?? '—'}</b></span><span><small>OUT</small><b>{tokens.partial && tokens.output !== null ? '≈ ' : ''}{tokens.output?.toLocaleString('es-CO') ?? '—'}</b></span><span><small>TOTAL</small><b>{tokens.partial && tokens.total !== null ? '≈ ' : ''}{tokens.total?.toLocaleString('es-CO') ?? '—'}</b></span></span><ChevronDown size={15} /></summary>
    <div className="token-metric-grid"><div><small>Input tokens</small><b>{tokens.partial && tokens.input !== null ? '≈ ' : ''}{format(tokens.input)}</b></div><div><small>Output tokens</small><b>{tokens.partial && tokens.output !== null ? '≈ ' : ''}{format(tokens.output)}</b></div><div><small>Total tokens</small><b>{tokens.partial && tokens.total !== null ? '≈ ' : ''}{format(tokens.total)}</b></div></div>
    <div className="metric-grid"><div><small>Solicitud</small><b>{metrics.request_id}</b></div><div><small>Latencia total</small><b>{format(metrics.total_ms)} ms</b></div><div><small>Modelos</small><b>{metrics.llm_models?.join(' · ') || '—'}</b></div><div><small>Intentos SQL</small><b>{metrics.sql_attempts ?? 0}</b></div>{['rag_ms','sql_agent_ms','sql_execution_ms','analyzer_ms','charts_ms'].map(key => <div key={key}><small>{({rag_ms:'RAG',sql_agent_ms:'Agente SQL',sql_execution_ms:'Ejecución SQL',analyzer_ms:'Analizador',charts_ms:'Gráficas'})[key]}</small><b>{format(metrics[key])} ms</b></div>)}{Object.entries(metrics.llm_by_component || {}).map(([name,value]) => <div key={name}><small>{name}</small><b>{value.input_tokens ?? '—'} in · {value.output_tokens ?? '—'} out</b></div>)}</div>
  </details>
}

function AgentSteps({ steps = [] }) {
  const [open, setOpen] = useState(null)
  if (!steps.length) return null
  const actualNodes = steps.map((step,index) => {
    const action = step.action || ''
    const known = action.includes('list_tables') ? ['Tablas Gold',List,'Inventario de fuentes autorizadas']
      : action.includes('schema') ? ['Esquema',Layers3,'Lectura de columnas y estructura']
      : action.includes('checker') ? ['Revisión SQL',ScanSearch,'Validación de consulta']
      : action.includes('query') ? ['Ejecución SQL',Database,'Lectura de datos en Neon']
      : [action || 'Herramienta',Bot,'Paso del agente']
    return { id:`tool-${step.step_number || index}`,kind:'tool',step,index,title:known[0],subtitle:action,description:known[2],Icon:known[1] }
  })
  const nodes = [
    {id:'rag',kind:'system',title:'Contexto RAG',subtitle:'pgvector',description:'Recupera reglas de negocio y ejemplos relevantes.',Icon:Search},
    {id:'agent',kind:'system',title:'SQL Agent',subtitle:'planificación',description:'Interpreta la pregunta y elige herramientas de consulta.',Icon:Bot},
    ...actualNodes,
    {id:'analysis',kind:'system',title:'Response Analyzer',subtitle:'síntesis',description:'Resume las filas obtenidas y propone una visualización.',Icon:Sparkles},
  ]
  const selectedNode = node => setOpen(current => current === node.id ? null : node.id)
  return <section className="panel steps-panel flow-panel">
    <div className="panel-heading compact"><div><span className="eyebrow">AGENT TRACE · {nodes.length} ETAPAS</span><h3>Flujo de ejecución</h3></div><span className="flow-route"><span/> RAG <ArrowRight size={11}/> GOLD</span></div>
    <div className="flow-scroll"><motion.div className="agent-flow" initial="hidden" animate="show" variants={{ hidden:{}, show:{ transition:{ staggerChildren:.075 } } }}>
      {nodes.map((node,index) => {
        const Icon = node.Icon
        const isOpen = open === node.id
        return <div className="flow-unit" key={node.id}>
          <motion.div className={`flow-node ${node.kind} ${isOpen ? 'expanded' : ''}`} variants={{ hidden:{opacity:0,y:9,scale:.98}, show:{opacity:1,y:0,scale:1} }} transition={{duration:.24}}>
            <button aria-expanded={isOpen} onClick={() => selectedNode(node)}>
              <span className="flow-node-top"><span className="flow-node-icon"><Icon size={14}/></span><span className="flow-node-state"><i/> DONE</span></span>
              <span className="flow-node-label">{node.title}</span><span className="flow-node-subtitle">{node.subtitle}</span><span className="flow-node-index">{String(index+1).padStart(2,'0')}</span>
            </button>
            <AnimatePresence initial={false}>{isOpen && <motion.div className="flow-node-detail" initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}}><p>{node.description}</p>{node.kind === 'tool' && <><small>INPUT</small><pre>{typeof node.step.action_input === 'string' ? node.step.action_input : JSON.stringify(node.step.action_input,null,2)}</pre><small>OBSERVATION</small><pre>{node.step.observation || 'Sin observación'}</pre></>}</motion.div>}</AnimatePresence>
          </motion.div>
          {index < nodes.length - 1 && <div className="flow-connector"><i/><ArrowRight size={12}/></div>}
        </div>
      })}
    </motion.div></div>
  </section>
}

export default function AnswerCard({ result, onRerun, onRetry }) {
  const [copied, setCopied] = useState(false)
  const outOfDomain = result.error_code === 'out_of_domain' || (!result.sql_query && /techstore|analítica|dominio/i.test(result.answer) && result.success)
  const clarification = !result.sql_query && !outOfDomain && result.success
  const copySql = async () => { try { await navigator.clipboard.writeText(result.sql_query); setCopied(true); setTimeout(() => setCopied(false), 1800) } catch { setCopied(false) } }
  return <motion.article className="answer-stack" initial={{opacity:0,y:18}} animate={{opacity:1,y:0}} transition={{duration:.4}}>
    {result.fromCache && <div className="cache-banner"><span><span className="cache-dot" /> Desde caché</span><button onClick={onRerun}>Re-ejecutar en vivo ↗</button></div>}
    {!result.success ? <div className="panel special-card error-card"><AlertCircle size={22}/><div><h3>No pudimos completar el análisis</h3><p>Inténtalo de nuevo en un momento.</p></div><button onClick={onRetry}>Reintentar</button></div> : outOfDomain ? <div className="panel special-card"><CircleHelp size={23}/><div><h3>Exploremos TechStore</h3><p>Soy tu asistente de analítica. Puedo ayudarte con ventas, productos, devoluciones, garantías y sucursales.</p></div></div> : clarification ? <div className="panel special-card"><CircleHelp size={23}/><div><h3>¿Me ayudas a precisar la consulta?</h3><p><ReactMarkdown remarkPlugins={[remarkGfm]}>{result.answer}</ReactMarkdown></p><p>Prueba una pregunta sugerida para continuar.</p></div></div> : <>
      <div className="panel answer-panel"><div className="answer-label"><span className="answer-spark">✳</span><span>ANÁLISIS</span>{result.analysis_error && <span className="warning-label">Análisis parcial</span>}</div><div className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{result.answer || ''}</ReactMarkdown></div>{result.analysis_error && <div className="analysis-warning"><AlertCircle size={15}/><span>{result.analysis_error}</span></div>}</div>
      {(result.table_data || result.chart_url) && <DataView key={result.metrics?.request_id || result.question} data={result.table_data} spec={result.chart_spec} chartUrl={result.chart_url ? `${(import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1').replace(/\/api\/v1\/?$/,'')}${result.chart_url}` : null} />}
      {result.sql_query && <section className="panel sql-panel"><div className="panel-heading compact"><div><span className="eyebrow">CONSULTA AUDITADA</span><h3>SQL ejecutado</h3></div><span className="safe-badge"><ShieldCheck size={13}/> Solo lectura · sqlglot</span></div><div className="sql-code-head"><span><Code2 size={14}/> PostgreSQL</span><button onClick={copySql}>{copied ? <Check size={14}/> : <Copy size={14}/>} {copied ? 'Copiado' : 'Copiar SQL'}</button></div><pre className="sql-code"><code><HighlightedSql sql={result.sql_query}/></code></pre></section>}
      <AgentSteps steps={result.steps}/><MetricStrip metrics={result.metrics}/>
      <div className="pipeline-complete"><Pipeline steps={result.steps}/></div>
    </>}
  </motion.article>
}
