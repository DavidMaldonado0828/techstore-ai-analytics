const asCount = value => {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null
  const count = Number(value)
  return Number.isSafeInteger(count) && count >= 0 ? count : null
}

const sumKnown = values => {
  const known = values.filter(value => value !== null)
  return { value:known.length ? known.reduce((sum, value) => sum + value, 0) : null, complete:known.length === values.length }
}

export function extractTokenUsage(metrics) {
  if (!metrics) return { input:null, output:null, total:null, calls:0 }
  const details = Array.isArray(metrics.llm_call_details) ? metrics.llm_call_details : []
  const inputDetails = sumKnown(details.map(call => asCount(call.input_tokens)))
  const outputDetails = sumKnown(details.map(call => asCount(call.output_tokens)))
  const totalDetails = sumKnown(details.map(call => asCount(call.total_tokens)))
  const reportedInput = asCount(metrics.input_tokens)
  const reportedOutput = asCount(metrics.output_tokens)
  const reportedTotal = asCount(metrics.total_tokens)
  const input = reportedInput === null || (reportedInput === 0 && inputDetails.value > 0) ? inputDetails.value : reportedInput
  const output = reportedOutput === null || (reportedOutput === 0 && outputDetails.value > 0) ? outputDetails.value : reportedOutput
  const total = reportedTotal === null || (reportedTotal === 0 && totalDetails.value > 0)
    ? (input !== null && output !== null ? input + output : totalDetails.value)
    : reportedTotal
  const partial = details.length > 0 && (
    (reportedInput === 0 && inputDetails.value > 0)
    || (reportedOutput === 0 && outputDetails.value > 0)
    || (reportedTotal === 0 && totalDetails.value > 0)
    ||
    (input === inputDetails.value && !inputDetails.complete)
    || (output === outputDetails.value && !outputDetails.complete)
    || (reportedTotal === null && !totalDetails.complete && !(input !== null && output !== null && inputDetails.complete && outputDetails.complete))
  )
  return { input, output, total, calls:asCount(metrics.llm_calls) ?? details.length, partial }
}
