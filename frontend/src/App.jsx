import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, MotionConfig, motion } from 'framer-motion'
import { Activity, ArrowRight, ArrowUpRight, BarChart3, Bell, Check, ChevronDown, Clock3, Command, Database, LayoutDashboard, Menu, MessageSquareText, Plus, Search, Send, Settings2, ShoppingBag, Sparkles, X, Zap, Gauge } from 'lucide-react'
import { ask, getHealth, suggestions } from './services/api.js'
import { extractTokenUsage } from './services/tokenUsage.js'
import Pipeline from './components/Pipeline.jsx'
import AnswerCard from './components/AnswerCard.jsx'
import CommandPalette from './components/CommandPalette.jsx'
import SessionPanel from './components/SessionPanel.jsx'
import LoginScreen from './components/LoginScreen.jsx'

const API_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1').replace(/\/$/, '')
const readSettings = () => {
  try { return { cache:localStorage.getItem('techstore-cache-enabled') !== 'false', reduceMotion:localStorage.getItem('techstore-reduced-motion') === 'true', compact:localStorage.getItem('techstore-compact') === 'true' } }
  catch { return { cache:true, reduceMotion:false, compact:false } }
}
const readUsage = () => {
  try {
    const stored = JSON.parse(localStorage.getItem('techstore-usage-ledger') || 'null')
    if (stored && Number(stored.total) > 0) return stored
    const history = JSON.parse(localStorage.getItem('techstore-history') || '[]')
    const unique = new Map()
    history.forEach(item => {
      const metrics = item.result?.metrics
      if (!metrics || item.result?.fromCache || extractTokenUsage(metrics).total === null) return
      const id = metrics.request_id || `${item.id}-${item.question}`
      unique.set(id, metrics)
    })
    const records = [...unique.values()]
    if (records.length) return {
      requests:records.length,
      calls:records.reduce((sum,metrics) => sum + (Number(metrics.llm_calls) || 0),0),
      input:records.reduce((sum,metrics) => sum + (extractTokenUsage(metrics).input || 0),0),
      output:records.reduce((sum,metrics) => sum + (extractTokenUsage(metrics).output || 0),0),
      total:records.reduce((sum,metrics) => sum + (extractTokenUsage(metrics).total || 0),0),
      partialRequests:records.filter(metrics => extractTokenUsage(metrics).partial).length,
      recentIds:records.map(metrics => metrics.request_id).filter(Boolean),
      source:'history',
    }
    return { requests:0, calls:0, input:0, output:0, total:0 }
  } catch { return { requests:0, calls:0, input:0, output:0, total:0 } }
}

function HealthPill({ health }) {
  const ok = health?.status === 'healthy'
  return <div className={`health-pill ${ok ? 'online' : 'offline'}`} title={health?.database?.error || 'Estado de FastAPI y Neon'}><span />{health ? ok ? 'NEON ONLINE' : 'NEON OFFLINE' : 'CONECTANDO'}</div>
}

function NotificationPopover({ events, onClose }) {
  return <motion.div className="notification-popover" initial={{opacity:0,y:-5,scale:.98}} animate={{opacity:1,y:0,scale:1}} exit={{opacity:0,y:-5,scale:.98}} transition={{duration:.16}}><div className="popover-head"><span>Actividad de sesión</span><button onClick={onClose} aria-label="Cerrar notificaciones"><X size={14}/></button></div>{events.length ? <div className="notification-list">{events.map(event => <div className="notification-event" key={event.id}><span className={`event-icon ${event.kind}`}><i/></span><span><b>{event.title}</b><small>{event.detail}</small><time>{new Date(event.createdAt).toLocaleTimeString('es-CO',{hour:'2-digit',minute:'2-digit'})}</time></span></div>)}</div> : <div className="notification-empty"><Check size={18}/><b>Todo al día</b><small>Los eventos de esta sesión aparecerán aquí.</small></div>}</motion.div>
}

export default function App() {
  const [sessionUser,setSessionUser] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem('techstore-session-user') || 'null') } catch { return null }
  })
  const [health,setHealth] = useState(null)
  const [question,setQuestion] = useState('')
  const [loading,setLoading] = useState(false)
  const [pipelineStage,setPipelineStage] = useState(0)
  const [error,setError] = useState('')
  const [result,setResult] = useState(null)
  const [history,setHistory] = useState(() => { try { return JSON.parse(localStorage.getItem('techstore-history') || '[]') } catch { return [] } })
  const [usage,setUsage] = useState(readUsage)
  const [events,setEvents] = useState([])
  const [unread,setUnread] = useState(0)
  const [showNotifications,setShowNotifications] = useState(false)
  const [panel,setPanel] = useState(null)
  const [palette,setPalette] = useState(false)
  const [settings,setSettings] = useState(readSettings)
  const [mobileNav,setMobileNav] = useState(false)
  const [spotlight,setSpotlight] = useState(false)
  const [newQueryMessage,setNewQueryMessage] = useState(false)
  const inputRef = useRef(null)
  const lastHealthStatus = useRef(null)
  const viewState = loading ? 'loading' : result ? 'result' : 'empty'
  const handleLogin = useCallback((user) => {
    try { sessionStorage.setItem('techstore-session-user', JSON.stringify(user)) } catch { /* Session storage is optional. */ }
    setSessionUser(user)
  },[])
  const pushEvent = useCallback((kind,title,detail) => {
    setEvents(current => [{id:crypto.randomUUID?.() || `${Date.now()}-${Math.random()}`,kind,title,detail,createdAt:new Date().toISOString()},...current].slice(0,30))
    setUnread(count => count + 1)
  },[])

  useEffect(() => {
    let alive = true
    const refresh = async () => {
      try {
        const state = await getHealth()
        if (!alive) return
        setHealth(state)
        if (lastHealthStatus.current !== state.status) {
          const healthy = state.status === 'healthy'
          pushEvent(healthy ? 'success' : 'warning',healthy ? 'Neon conectado' : 'Warehouse no disponible',healthy ? `Esquema ${state.database?.schema || 'gold'} · ${state.llm_model || 'modelo listo'}` : 'Se revisará la conexión automáticamente.')
          lastHealthStatus.current = state.status
        }
      } catch {
        if (!alive) return
        setHealth({status:'unhealthy'})
        if (lastHealthStatus.current !== 'unreachable') pushEvent('warning','API sin respuesta','No fue posible consultar el health check.')
        lastHealthStatus.current = 'unreachable'
      }
    }
    refresh()
    const timer = setInterval(refresh,30000)
    return () => { alive = false; clearInterval(timer) }
  },[pushEvent])

  useEffect(() => { try { localStorage.setItem('techstore-history',JSON.stringify(history.slice(0,50))) } catch { /* Storage is optional. */ } },[history])
  useEffect(() => { try { localStorage.setItem('techstore-usage-ledger',JSON.stringify(usage)) } catch { /* Usage tracking remains active for this session. */ } },[usage])
  useEffect(() => { if (!loading) return; const timer = setInterval(() => setPipelineStage(stage => Math.min(stage + 1,3)),2600); return () => clearInterval(timer) },[loading])
  useEffect(() => {
    const onKeyDown = event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setPanel(null); setShowNotifications(false); setPalette(open => !open) }
      if (event.key === 'Escape') { setPalette(false); setPanel(null); setShowNotifications(false) }
    }
    window.addEventListener('keydown',onKeyDown)
    return () => window.removeEventListener('keydown',onKeyDown)
  },[])
  useEffect(() => {
    try {
      localStorage.setItem('techstore-cache-enabled',String(settings.cache))
      localStorage.setItem('techstore-reduced-motion',String(settings.reduceMotion))
      localStorage.setItem('techstore-compact',String(settings.compact))
    } catch { /* Settings remain active for this session. */ }
  },[settings])

  const submit = async (value = question, force = false) => {
    const text = value.trim()
    if (!text || loading) return
    setQuestion(text); setPipelineStage(0); setLoading(true); setError(''); setResult(null)
    try {
      const response = await ask(text,{force:force || !settings.cache})
      if (!settings.cache) { try { localStorage.removeItem('techstore-query-cache') } catch { /* Ignore blocked storage. */ } }
      setResult(response); setQuestion('')
      const item = {id:Date.now(),createdAt:new Date().toISOString(),question:text,result:response}
      setHistory(current => [item,...current.filter(entry => entry.question !== text)].slice(0,50))
      const rows = response.table_data?.rows?.length || 0
      const metrics = response.metrics
      const tokenUsage = extractTokenUsage(metrics)
      if (!response.fromCache && tokenUsage.total !== null) {
        setUsage(current => {
          const requestId = metrics.request_id
          if (requestId && current.recentIds?.includes(requestId)) return current
          return {
            requests:current.requests + 1,
            calls:current.calls + tokenUsage.calls,
            input:current.input + (tokenUsage.input ?? 0),
            output:current.output + (tokenUsage.output ?? 0),
            total:current.total + tokenUsage.total,
            partialRequests:(current.partialRequests || 0) + (tokenUsage.partial ? 1 : 0),
            recentIds:requestId ? [...(current.recentIds || []).slice(-499),requestId] : current.recentIds || [],
            updatedAt:new Date().toISOString(),
          }
        })
      }
      if (response.fromCache) pushEvent('cache','Respuesta desde caché',text)
      else if (!response.success) pushEvent('warning','Consulta con error',response.error || 'La consulta no pudo completarse.')
      else pushEvent('query','Consulta ejecutada',`${text} · ${rows.toLocaleString('es-CO')} filas`)
      if (!response.fromCache && response.metrics?.llm_models?.some(model => /gemini/i.test(model))) pushEvent('fallback','Fallback Gemini',response.metrics.llm_models.join(' · '))
    } catch (err) {
      setError(err.message || 'No pudimos conectar con el servicio.')
      pushEvent('warning','Fallo de consulta',err.message || 'No fue posible conectar con la API.')
    } finally { setLoading(false) }
  }

  const restore = item => { setResult(item.result); setQuestion(''); setError(''); setMobileNav(false); window.scrollTo({top:0,behavior:settings.reduceMotion ? 'auto' : 'smooth'}) }
  const startNewQuery = () => {
    setResult(null); setError(''); setQuestion(''); setPalette(false); setPanel(null); setShowNotifications(false); setMobileNav(false)
    setSpotlight(true); setNewQueryMessage(true)
    window.setTimeout(() => { inputRef.current?.focus(); inputRef.current?.scrollIntoView({behavior:settings.reduceMotion ? 'auto' : 'smooth',block:'center'}) },80)
    window.setTimeout(() => setSpotlight(false),1450)
    window.setTimeout(() => setNewQueryMessage(false),1900)
  }
  const openPanel = name => { setPanel(name); setPalette(false); setShowNotifications(false); setMobileNav(false) }
  const handleSetting = (name,value) => setSettings(current => ({...current,[name]:value}))
  const clearHistory = () => { setHistory([]); setResult(null); try { localStorage.removeItem('techstore-history') } catch { /* Ignore blocked storage. */ } }
  const clearCache = () => { try { localStorage.removeItem('techstore-query-cache') } catch { /* Ignore blocked storage. */ } pushEvent('info','Caché limpiada','Se eliminaron las respuestas locales guardadas.') }
  const querySuggestions = useMemo(() => suggestions.map((item,index) => ({question:item,caption:['BARRAS · TOP PRODUCTOS','LÍNEA · TENDENCIA MENSUAL','TORTA · PARTICIPACIÓN','DISPERSIÓN · RELACIÓN','HISTOGRAMA · DISTRIBUCIÓN'][index],icon:[<BarChart3/>,<Activity/>,<ShoppingBag/>,<ArrowRight/>,<Clock3/>][index]})),[])

  return <MotionConfig reducedMotion={settings.reduceMotion ? 'always' : 'user'}>
    <AnimatePresence mode="wait">
      {!sessionUser ? (
        <motion.div
          key="login"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, scale: 0.97 }}
          transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
        >
          <LoginScreen onLogin={handleLogin} />
        </motion.div>
      ) : (
        <motion.div
          key="app"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
          className={`app-shell tech-shell ${settings.compact ? 'compact-view' : ''} ${settings.reduceMotion ? 'reduce-motion' : ''}`}
        >
      <aside className={`sidebar tech-sidebar ${mobileNav ? 'mobile-open' : ''}`}><div className="brand"><div className="brand-mark"><ShoppingBag size={17}/><span>✳</span></div><div><b>TechStore</b><small>AI / ANALYTICS</small></div><button className="mobile-close" onClick={() => setMobileNav(false)} aria-label="Cerrar menú"><X size={17}/></button></div>
        <div className="nav-caption">WORKSPACE</div><nav><button className="nav-item active" onClick={startNewQuery}><LayoutDashboard size={16}/> Panel analítico <span className="nav-active-mark"/></button><button className="nav-item" onClick={() => setPalette(true)}><MessageSquareText size={16}/> Nueva consulta <kbd>⌘ K</kbd></button><button className="nav-item" onClick={() => openPanel('history')}><Clock3 size={16}/> Historial <span className="nav-count">{history.length}</span></button><button className="nav-item" onClick={() => openPanel('usage')}><Gauge size={16}/> Consumo de IA</button><button className="nav-item" onClick={() => openPanel('sources')}><Database size={16}/> Fuentes de datos</button></nav>
        <div className="nav-caption history-caption">RECIENTES <button onClick={() => openPanel('history')}>VER TODO</button></div><div className="history-list">{history.length ? history.slice(0,5).map(item => <button key={item.id} onClick={() => restore(item)} className="history-item"><span className="history-led"/><span>{item.question}</span></button>) : <p className="history-empty">Sin consultas recientes.</p>}</div>
        <div className="sidebar-bottom"><button className="nav-item" onClick={() => openPanel('settings')}><Settings2 size={16}/> Ajustes</button><div className="profile"><div className="profile-avatar">AM</div><span><b>Analytics Manager</b><small>Sesión local</small></span><span className="profile-status">●</span></div></div>
      </aside>
      {mobileNav && <button className="nav-backdrop" onClick={() => setMobileNav(false)} aria-label="Cerrar menú"/>}
      <main className="main-area tech-main"><header className="topbar tech-topbar"><div className="topbar-left"><button className="mobile-menu" onClick={() => setMobileNav(true)} aria-label="Abrir menú"><Menu size={19}/></button><div className="breadcrumb"><span className="crumb-square"><LayoutDashboard size={12}/></span> WORKSPACE <span>/</span> <b>{result ? 'Consulta analítica' : 'AI overview'}</b></div></div><div className="topbar-right"><div className="api-indicator"><span/> API v1</div><HealthPill health={health}/><button className="icon-button notification" aria-label="Notificaciones" aria-expanded={showNotifications} onClick={() => { setShowNotifications(open => !open); setUnread(0); setPalette(false); setPanel(null) }}><Bell size={17}/>{unread > 0 && <i>{unread > 9 ? '9+' : unread}</i>}</button><div className="top-avatar">AM</div><AnimatePresence>{showNotifications && <NotificationPopover events={events} onClose={() => setShowNotifications(false)}/>}</AnimatePresence></div></header>
        <div className="content-wrap tech-content"><div className="welcome-row tech-welcome"><div><div className="date-label"><span className="live-indicator"/> ANALYTICS ENVIRONMENT <i>·</i> <span>{new Date().toLocaleDateString('es-CO',{weekday:'short',day:'2-digit',month:'short'}).toUpperCase()}</span></div><h1>TechStore <span>Intelligence</span><span className="wave">✳</span></h1><p>Consulta el warehouse en lenguaje natural. Contexto RAG, SQL validado y respuestas con datos reales.</p></div><button className="new-query" onClick={startNewQuery}><Plus size={15}/> Nueva consulta</button></div>
          <section className="system-status-strip"><div><span className="status-led"/><span><small>MODELO</small><b title={health?.llm_model || ''}>{health?.llm_model || 'Esperando API'}</b></span></div><div><Database size={15}/><span><small>WAREHOUSE</small><b>{health?.status === 'healthy' ? `Neon · ${health.database?.schema || 'gold'}` : 'Conectando…'}</b></span></div><button onClick={() => openPanel('usage')}><Gauge size={15}/><span><small>CONSUMO LOCAL</small><b>{usage.requests ? `${usage.partialRequests ? '≈ ' : ''}${Number(usage.total || 0).toLocaleString('es-CO')} tokens · ver detalle` : 'Sin métricas todavía · ver detalle'}</b></span><ArrowUpRight size={13}/></button></section>
          <div className="metrics-overview tech-overview"><button className="overview-card" onClick={() => openPanel('sources')}><span className="overview-icon green"><Database size={16}/></span><span><small>WAREHOUSE</small><b>{health?.status === 'healthy' ? 'Neon conectado' : 'Estado pendiente'}</b></span><ArrowUpRight size={13} className="overview-link"/></button><button className="overview-card" onClick={() => openPanel('settings')}><span className="overview-icon purple"><Zap size={16}/></span><span><small>CACHÉ LOCAL</small><b>{settings.cache ? 'Activada' : 'Desactivada'}</b></span><ArrowUpRight size={13} className="overview-link"/></button><button className="overview-card" onClick={() => setPalette(true)}><span className="overview-icon yellow"><Command size={16}/></span><span><small>ACCESO RÁPIDO</small><b>Buscar pregunta</b></span><kbd>⌘ K</kbd></button></div>
          <section className={`query-section composer-section ${spotlight ? 'spotlight' : ''}`}><div className="section-title query-title composer-heading"><div><span className="eyebrow">NATURAL LANGUAGE TO VERIFIED SQL</span><h2>{viewState === 'result' ? 'Sigue explorando' : 'Pregunta a tus datos'}</h2></div>{newQueryMessage && <motion.span className="composer-feedback" initial={{opacity:0,x:8}} animate={{opacity:1,x:0}} exit={{opacity:0}}>Listo para una nueva consulta <Check size={13}/></motion.span>}</div><form className="composer" onSubmit={event => {event.preventDefault();submit()}}><div className="composer-top"><span className="composer-spark"><Sparkles size={16}/></span><input ref={inputRef} aria-label="Escribe tu pregunta de analítica" value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ej. ¿Qué categoría generó más ingresos este trimestre?" disabled={loading}/><button type="submit" aria-label="Enviar pregunta" disabled={loading || question.trim().length < 3}>{loading ? <Activity size={16}/> : <Send size={16}/>}</button></div><div className="composer-bottom"><span><Command size={12}/> <kbd>Enter</kbd> consultar <i/> <kbd>Ctrl / ⌘ K</kbd> búsqueda</span><span><span className="composer-lock">◈</span> SQL de solo lectura</span></div></form><div className="privacy-note"><span className="live-indicator"/> Consultas procesadas con permisos de lectura · resultados guardados localmente según tus ajustes</div></section>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div className="state-view" key={viewState} initial={{opacity:0,y:8,scale:.995}} animate={{opacity:1,y:0,scale:1}} exit={{opacity:0,y:-6,scale:.997}} transition={{duration:.22,ease:'easeOut'}}>
              {viewState === 'empty' && <section className="suggestion-section tech-suggestions"><div className="section-title"><div><span className="eyebrow">QUERY STARTERS <i/></span><h2>¿Qué señal buscamos?</h2></div><button onClick={() => setPalette(true)}><Search size={13}/> Explorar <kbd>Ctrl / ⌘ K</kbd></button></div><div className="suggestion-grid">{querySuggestions.map(({question:example,caption,icon},index) => <motion.button key={example} className={`suggestion-card tech-suggestion suggestion-${index}`} onClick={() => submit(example)} whileHover={{y:-2}} whileTap={{scale:.99}}><span className="suggestion-icon">{icon}</span><span><small>{caption}</small><b>{example}</b></span><ArrowUpRight size={14} className="suggestion-arrow"/></motion.button>)}</div></section>}
              {viewState === 'loading' && <section className="panel loading-panel tech-loading"><div className="loading-title"><span className="loading-orb"><Sparkles size={16}/></span><div><b>Consultando el conocimiento de TechStore</b><small>Recuperación semántica · agente SQL · validación · análisis</small></div><span className="request-live"><i/> RUNNING</span></div><Pipeline active stage={pipelineStage}/><div className="loading-foot">Esperando una respuesta verificada <span className="loading-dots"><i/><i/><i/></span></div></section>}
              {viewState === 'result' && <section className="query-section with-result"><div className="section-title query-title"><div><span className="eyebrow">QUERY RESPONSE <i/></span><h2>Resultado del análisis</h2></div><span className="result-context"><span/> {result.fromCache ? 'CACHE HIT' : 'COMPLETADO'}</span></div><AnswerCard result={result} onRerun={() => submit(result.question,true)} onRetry={() => submit(result.question,true)}/></section>}
            </motion.div>
          </AnimatePresence>
          {error && <div role="alert" className="error-message"><span>{error}</span><button onClick={() => submit(question,true)}>Reintentar</button></div>}
          <footer className="page-footer"><span>TECHSTORE / AI ANALYTICS <i>·</i> API {health ? health.status : 'checking'}</span><span>RAG <b>pgvector</b> <i>→</i> SQL <b>sqlglot</b> <i>→</i> GOLD</span></footer>
        </div>
      </main>
      <AnimatePresence>{palette && <CommandPalette history={history} onQuery={value => submit(value)} onRestore={restore} onClose={() => setPalette(false)}/>}</AnimatePresence>
      <SessionPanel panel={panel} onClose={() => setPanel(null)} history={history} onRestore={restore} onClearHistory={clearHistory} health={health} settings={settings} onSettingChange={handleSetting} onClearCache={clearCache} apiUrl={API_URL} usage={usage}/>
        </motion.div>
      )}
    </AnimatePresence>
  </MotionConfig>
}
