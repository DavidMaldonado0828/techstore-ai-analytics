import { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts'
import { Download, Search, Sparkles } from 'lucide-react'
import AnimatedNumber from './AnimatedNumber.jsx'

const colors = ['#b8ef5c', '#78b7a4', '#f4b183', '#a89be7', '#ef8d91', '#67a9dc']
const numberValue = value => {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (value === null || value === undefined || typeof value === 'boolean') return null
  let normalized = String(value).trim().replace(/\s/g, '')
  if (!normalized) return null
  if (normalized.includes(',') && normalized.includes('.')) {
    normalized = normalized.lastIndexOf(',') > normalized.lastIndexOf('.')
      ? normalized.replace(/\./g, '').replace(',', '.')
      : normalized.replace(/,/g, '')
  } else if (normalized.includes(',')) {
    const groups = normalized.split(',')
    normalized = groups.length > 2 || groups.at(-1).length === 3
      ? groups.join('')
      : normalized.replace(',', '.')
  }
  const parsed = Number(normalized)
  return Number.isFinite(parsed) ? parsed : null
}
const csvCell = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`
const compactNumber = new Intl.NumberFormat('es-CO', { notation:'compact', maximumFractionDigits:1 })
const fullNumber = new Intl.NumberFormat('es-CO', { maximumFractionDigits:2 })
const chartTypes = ['bar','line','pie','scatter','histogram','boxplot']
const chartNames = {bar:'barras',line:'línea',pie:'torta',scatter:'dispersión',histogram:'histograma',boxplot:'caja y bigotes'}
const formatAxisValue = value => numberValue(value) === null ? value : compactNumber.format(numberValue(value))
const formatFullValue = value => numberValue(value) === null ? value : fullNumber.format(numberValue(value))
const wrapCategory = (value, limit = 18) => {
  const words = String(value ?? '—').split(/\s+/)
  const lines = []
  let line = ''
  words.forEach(word => {
    while (word.length > limit) {
      if (line) { lines.push(line); line = '' }
      lines.push(word.slice(0, limit))
      word = word.slice(limit)
    }
    if (line && `${line} ${word}`.length > limit) { lines.push(line); line = word }
    else line = line ? `${line} ${word}` : word
  })
  if (line) lines.push(line)
  return lines.length ? lines : ['—']
}
const CategoryTick = ({ x, y, payload }) => {
  const label = String(payload?.value ?? '—')
  const lines = wrapCategory(label)
  return <g transform={`translate(${x},${y})`}><title>{label}</title><text textAnchor="middle" fill="#91a5aa" fontSize={9}>{lines.map((line,index) => <tspan key={`${index}-${line}`} x="0" dy={index === 0 ? 12 : 11}>{line}</tspan>)}</text></g>
}
const formatTableValue = (value,column) => {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return fullNumber.format(value)
  if (/int|numeric|decimal|float|double|real|money/i.test(column.type || '') && numberValue(value) !== null) return fullNumber.format(numberValue(value))
  return value
}

export function DataView({ data, spec, chartUrl }) {
  const [mode, setMode] = useState('chart')
  const [type, setType] = useState(() => chartTypes.includes(spec?.chart_type) ? spec.chart_type : 'bar')
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState({ key: '', direction: 1 })
  const [chartExportMessage, setChartExportMessage] = useState('')
  const chartRef = useRef(null)
  const viewportRef = useRef(null)
  const [viewportWidth, setViewportWidth] = useState(0)
  useEffect(() => {
    setType(chartTypes.includes(spec?.chart_type) ? spec.chart_type : 'bar')
  }, [spec?.chart_type])
  const columns = data?.columns || []
  const rows = data?.rows || []
  const filtered = useMemo(() => rows.filter(row => Object.values(row).some(value => String(value ?? '').toLowerCase().includes(search.toLowerCase()))).sort((a,b) => {
    if (!sort.key) return 0
    const av = a[sort.key], bv = b[sort.key]
    return (numberValue(av) !== null && numberValue(bv) !== null ? numberValue(av) - numberValue(bv) : String(av ?? '').localeCompare(String(bv ?? ''), 'es')) * sort.direction
  }), [rows, search, sort])
  const x = spec?.x_column || spec?.x_col || columns[0]?.name
  const y = spec?.y_column || spec?.y_col || columns.find(c => c.name !== x && /int|numeric|decimal|float|double|real/i.test(c.type || ''))?.name || columns.find(c => c.name !== x)?.name
  const chartType = ['bar','line','pie','scatter','histogram','boxplot'].includes(type) ? type : 'bar'
  const recommendedType = chartTypes.includes(spec?.chart_type) ? spec.chart_type : null
  const chartRows = rows.map(row => ({
    ...row,
    [x]: chartType === 'scatter' ? numberValue(row[x]) : row[x],
    [y]: numberValue(row[y]),
  }))
  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(entries => setViewportWidth(entries[0]?.contentRect.width || 0))
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [mode])
  const exportCsv = () => {
    const content = [columns.map(c => csvCell(c.name)).join(','), ...filtered.map(row => columns.map(c => csvCell(row[c.name])).join(','))].join('\r\n')
    const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob(['\ufeff' + content], { type: 'text/csv;charset=utf-8' })); link.download = 'techstore-resultados.csv'; link.click(); URL.revokeObjectURL(link.href)
  }
  const exportChart = async () => {
    const svg = chartRef.current?.querySelector('svg')
    if (!svg) {
      if (chartUrl) {
        const link = document.createElement('a')
        link.href = chartUrl
        link.download = 'techstore-grafica.png'
        link.click()
        return
      }
      setChartExportMessage('La descarga no está disponible para esta visualización.')
      window.setTimeout(() => setChartExportMessage(''), 2600)
      return
    }
    const bounds = svg.getBoundingClientRect()
    const width = Math.max(1, Math.round(bounds.width))
    const height = Math.max(1, Math.round(bounds.height))
    const clone = svg.cloneNode(true)
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    clone.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink')
    clone.setAttribute('width', String(width))
    clone.setAttribute('height', String(height))
    const svgText = new XMLSerializer().serializeToString(clone)
    const svgUrl = URL.createObjectURL(new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' }))
    const image = new Image()
    image.onload = () => {
      const canvas = document.createElement('canvas')
      const scale = Math.min(2, 30000 / Math.max(width, height))
      canvas.width = width * scale
      canvas.height = height * scale
      const context = canvas.getContext('2d')
      if (!context) {
        URL.revokeObjectURL(svgUrl)
        setChartExportMessage('No se pudo preparar el archivo PNG.')
        return
      }
      context.fillStyle = '#0d1e25'
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.scale(scale, scale)
      context.drawImage(image, 0, 0, width, height)
      canvas.toBlob(blob => {
        URL.revokeObjectURL(svgUrl)
        if (!blob) {
          setChartExportMessage('No se pudo preparar el archivo PNG.')
          return
        }
        const pngUrl = URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = pngUrl
        link.download = 'techstore-grafica.png'
        link.click()
        window.setTimeout(() => URL.revokeObjectURL(pngUrl), 1000)
        setChartExportMessage('PNG descargado · gráfica actual')
        window.setTimeout(() => setChartExportMessage(''), 2600)
      }, 'image/png')
    }
    image.onerror = () => {
      URL.revokeObjectURL(svgUrl)
      setChartExportMessage('No se pudo convertir esta gráfica a PNG.')
      window.setTimeout(() => setChartExportMessage(''), 2600)
    }
    image.src = svgUrl
  }
  const title = spec?.title || 'Visualización de resultados'
  const metricColumn = columns.find(column => column.name === y) || columns.find(column => /int|numeric|decimal|float|double|real/i.test(column.type || '') && rows.some(row => numberValue(row[column.name]) !== null))
  const metricValues = metricColumn ? rows.map(row => numberValue(row[metricColumn.name])).filter(value => value !== null) : []
  const metricTotal = metricValues.reduce((sum,value) => sum + value,0)
  const metricMax = metricValues.length ? Math.max(...metricValues) : null
  const longestCategory = chartRows.reduce((longest,row) => Math.max(longest,String(row[x] ?? '').length),0)
  const widthPerPoint = ['bar','line'].includes(chartType)
    ? Math.max(96,Math.min(230,longestCategory * 5.5 + 18))
    : 48
  const categoryLines = chartRows.map(row => wrapCategory(row[x]).length)
  const categoryAxisHeight = ['bar','line'].includes(chartType) ? Math.min(360,Math.max(42,Math.max(1,...categoryLines) * 12 + 12)) : 28
  const chartHeight = ['bar','line'].includes(chartType) ? 250 + Math.max(0,categoryAxisHeight - 42) : 250
  const chartMinWidth = ['bar','line','scatter'].includes(chartType)
    ? `${Math.max(viewportWidth, Math.min(28000, chartRows.length * widthPerPoint + 100))}px`
    : `${Math.max(viewportWidth, 1)}px`
  const common = { margin: { top: 12, right: 14, left: 0, bottom: 8 } }
  const xAxis = <XAxis dataKey={x} type={chartType === 'scatter' ? 'number' : 'category'} domain={chartType === 'scatter' ? ['auto','auto'] : undefined} interval={chartType === 'scatter' ? 'preserveStartEnd' : 0} height={chartType === 'scatter' ? 28 : categoryAxisHeight} tick={chartType === 'scatter' ? { fill: '#91a5aa', fontSize: 9 } : <CategoryTick/>} tickLine={false} axisLine={false} tickFormatter={chartType === 'scatter' ? formatAxisValue : undefined} />
  const yAxis = <YAxis type="number" tickLine={false} axisLine={false} width={64} tick={{ fill: '#91a5aa', fontSize: 9 }} tickFormatter={formatAxisValue} />
  const tooltip = <Tooltip cursor={{ fill: '#edf2eb', fillOpacity: .06 }} formatter={value => formatFullValue(value)} labelFormatter={label => chartType === 'scatter' ? formatFullValue(label) : label} contentStyle={{ border: '1px solid #28505a', borderRadius: 8, background:'#0b1b21', color:'#d5e5e8', boxShadow: '0 8px 30px #0005', fontSize:11 }} />
  const drawChart = () => {
    if (!data) return chartUrl ? <img className="fallback-chart" src={chartUrl} alt={title} /> : <div className="empty-chart">No hay datos de visualización para esta respuesta.</div>
    if (!y || (chartType !== 'histogram' && chartType !== 'boxplot' && !x)) return <div className="empty-chart">No hay suficientes columnas para esta gráfica. Consulta la tabla de datos.</div>
    if (chartRows.length === 0) return <div className="empty-chart">La consulta no devolvió filas para graficar.</div>
    if (chartType !== 'boxplot' && !chartRows.some(row => numberValue(row[y]) !== null)) return <div className="empty-chart">La columna {y} no contiene valores numéricos para graficar.</div>
    if (chartType === 'scatter' && !chartRows.some(row => numberValue(row[x]) !== null && numberValue(row[y]) !== null)) return <div className="empty-chart">La dispersión necesita valores numéricos válidos en ambos ejes.</div>
    if (chartType === 'pie' && chartRows.some(row => numberValue(row[y]) < 0)) return <div className="empty-chart">La gráfica de torta requiere valores no negativos. Prueba barras o línea.</div>
    if (chartType === 'pie') return <ResponsiveContainer><PieChart><Pie data={chartRows} nameKey={x} dataKey={y} innerRadius={58} outerRadius={106} paddingAngle={3} animationDuration={700}>{chartRows.map((_, i) => <Cell key={i} fill={colors[i % colors.length]} />)}</Pie>{tooltip}<Legend wrapperStyle={{fontSize:10}} formatter={value => <span style={{color:'#a9c1c5'}}>{value}</span>} /></PieChart></ResponsiveContainer>
    if (chartType === 'scatter') return <ResponsiveContainer><ScatterChart {...common}>{xAxis}{yAxis}{tooltip}<Scatter data={chartRows.filter(row => numberValue(row[x]) !== null && numberValue(row[y]) !== null)} dataKey={y} fill="#58dec2" /></ScatterChart></ResponsiveContainer>
    if (chartType === 'line') return <ResponsiveContainer><LineChart data={chartRows} {...common}><CartesianGrid vertical={false} stroke="#1e363e" />{xAxis}{yAxis}{tooltip}<Line type="monotone" dataKey={y} stroke="#58dec2" strokeWidth={2.5} dot={{ r: 3, fill: '#92f2dc', strokeWidth: 1 }} animationDuration={700} /></LineChart></ResponsiveContainer>
    if (chartType === 'histogram') {
      const values = chartRows.map(r => numberValue(r[y])).filter(v => v !== null)
      if (values.length === 0) return <div className="empty-chart">No hay valores numéricos para construir el histograma.</div>
      const min = Math.min(...values), max = Math.max(...values), size = Math.max((max - min) / 6, 1)
      const bins = Array.from({ length: 6 }, (_, i) => ({ range: `${(min + i * size).toFixed(0)}–${(min + (i + 1) * size).toFixed(0)}`, count: values.filter(v => v >= min + i * size && (i === 5 ? v <= max : v < min + (i + 1) * size)).length }))
      return <ResponsiveContainer><BarChart data={bins} {...common}><CartesianGrid vertical={false} stroke="#1e363e" /><XAxis dataKey="range" tickLine={false} axisLine={false} tick={{ fill:'#91a5aa', fontSize:9 }} />{yAxis}{tooltip}<Bar dataKey="count" fill="#58dec2" radius={[5,5,0,0]} animationDuration={650} /></BarChart></ResponsiveContainer>
    }
    if (chartType === 'boxplot') {
      const values = chartRows.map(r => numberValue(r[y])).filter(v => v !== null).sort((a,b) => a-b)
      if (!values.length) return <div className="empty-chart">No hay valores numéricos para construir el boxplot.</div>
      const q = p => values[Math.floor((values.length - 1) * p)]
      const min = q(0), first = q(.25), median = q(.5), third = q(.75), max = q(1)
      const range = max - min || 1
      const position = value => `${((value - min) / range) * 100}%`
      return <div className="boxplot"><div><small>Distribución · {y}</small><strong>{formatFullValue(first)} — {formatFullValue(third)}</strong><span>Mín {formatFullValue(min)} <i /> Mediana {formatFullValue(median)} <i /> Máx {formatFullValue(max)}</span></div><div className="boxplot-track"><span style={{left:position(min)}}/><b style={{left:position(first),width:`${((third-first)/range)*100}%`}}/><strong style={{left:position(median)}}/><span style={{left:position(max)}}/></div></div>
    }
    return <ResponsiveContainer><BarChart data={chartRows} {...common}><CartesianGrid vertical={false} stroke="#1e363e" />{xAxis}{yAxis}{tooltip}<Bar dataKey={y} fill="#58dec2" radius={[5,5,0,0]} animationDuration={700} /></BarChart></ResponsiveContainer>
  }
  return <motion.section className="panel data-panel" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .35 }}>
    <div className="panel-heading"><div><span className="eyebrow">EXPLORA TUS DATOS</span><h3>{title}</h3></div><div className="view-toggle" role="tablist"><button aria-selected={mode === 'chart'} onClick={() => setMode('chart')}>Gráfica</button><button aria-selected={mode === 'table'} onClick={() => setMode('table')}>Tabla <span>{rows.length}</span></button></div></div>
    {metricValues.length > 0 && <div className="data-summary"><div><small>FILAS DEVUELTAS</small><b><AnimatedNumber value={rows.length}/></b></div><div><small>TOTAL · {metricColumn.name}</small><b><AnimatedNumber value={metricTotal} decimals={metricTotal % 1 ? 2 : 0}/></b></div><div><small>MÁXIMO · {metricColumn.name}</small><b><AnimatedNumber value={metricMax} decimals={metricMax % 1 ? 2 : 0}/></b></div></div>}
    {mode === 'chart' ? <>
      <div className="chart-toolbar">
        <span>{spec?.x_label || x} <i>↔</i> {spec?.y_label || y}</span>
        <div className="chart-actions">
          {recommendedType && <span className="chart-recommendation" title="Tipo elegido por el Response Analyzer"><Sparkles size={12}/> Recomendado por IA · {chartNames[recommendedType]}</span>}
          <select aria-label="Tipo de gráfica" value={chartType} onChange={e => setType(e.target.value)}>
            {chartTypes.map(t => <option key={t} value={t}>{({bar:'Barras',line:'Línea',pie:'Torta',scatter:'Dispersión',histogram:'Histograma',boxplot:'Caja y bigotes'})[t]}</option>)}
          </select>
          <button className="chart-export" onClick={exportChart}><Download size={13}/> Descargar PNG</button>
        </div>
      </div>
      <div className="chart-scroller" ref={viewportRef} aria-label="Gráfica desplazable; usa desplazamiento horizontal y vertical para explorar todos los datos"><div className="chart-area" ref={chartRef} style={{ minWidth:chartMinWidth,height:chartHeight }}>{drawChart()}</div></div>
      {chartExportMessage && <div className="chart-export-feedback" role="status">{chartExportMessage}</div>}
    </> : <>
      <div className="table-toolbar">
        <label><Search size={15}/><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Buscar en resultados"/></label>
        <button onClick={exportCsv}><Download size={14}/> Exportar CSV</button>
      </div>
      <div className="table-scroll"><table>
        <thead><tr>{columns.map(column => <th key={column.name}><button onClick={() => setSort(current => ({ key:column.name, direction:current.key === column.name ? -current.direction : 1 }))}>{column.name}<span>↕</span></button></th>)}</tr></thead>
        <tbody>{filtered.map((row,index) => <tr key={index}>{columns.map(column => <td key={column.name}>{formatTableValue(row[column.name],column)}</td>)}</tr>)}</tbody>
      </table>{filtered.length === 0 && <div className="empty-chart">Sin resultados para “{search}”</div>}</div>
    </>}
  </motion.section>
}
