/** Enlem/boylam metni → sayı. Türkçe ondalık virgülü kabul eder; belirsiz metinde null. */
export function parseCoord(text: string, limit: number): number | null {
  const s = text.trim().replace(',', '.')
  if (!/^[+-]?\d+(\.\d+)?$/.test(s)) return null
  const x = Number(s)
  return Math.abs(x) <= limit ? x : null
}

/** Haritalardan kopyalanan "41.0082, 28.9784" ya da "41,0082 28,9784" çiftini ayırır. */
export function splitPair(text: string): [string, string] | null {
  const m = /^\s*([+-]?\d+[.,]\d+)\s*[,;\s]\s*([+-]?\d+[.,]\d+)\s*$/.exec(text)
  return m ? [m[1], m[2]] : null
}
