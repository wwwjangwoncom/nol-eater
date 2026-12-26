// Bounded sampling. This hint must never be used for result caching or equality.
export function workloadProfile(input) {
  let budget = 24
  function visit(x, depth) {
    if (--budget < 0 || depth > 3) return ''
    if (typeof x === 'number') return 'n' + bucket(Math.abs(x))
    if (typeof x === 'string') return 's' + bucket(x.length)
    if (!x || typeof x !== 'object') return typeof x
    if (Array.isArray(x)) {
      const n = x.length
      return 'a' + bucket(n) + (n ? '[' + visit(x[0],depth+1) + ',' + visit(x[n-1],depth+1) + ']' : '')
    }
    let result = '{', count = 0
    for (const key in x) {
      if (!Object.hasOwn(x,key)) continue
      if (count++ >= 12 || budget <= 0) break
      result += key.slice(0,32) + ':' + visit(x[key],depth+1) + ','
    }
    return result + '}'
  }
  function bucket(n) { return n < 128 ? 0 : Math.floor(Math.log2(n) / 2) }
  return visit(input,0)
}

export {checkConnection as checkUnits} from './unit_contract.mjs'
