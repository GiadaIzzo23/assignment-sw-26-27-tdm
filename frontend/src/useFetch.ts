import { useEffect, useState } from 'react'

/** Loads data whenever `key` changes; returns [data, error]. */
export function useFetch<T>(load: () => Promise<T>, key: unknown[]): [T | undefined, string | undefined] {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string>()
  useEffect(() => {
    let alive = true
    load().then(d => alive && (setData(d), setError(undefined))).catch(e => alive && setError(String(e)))
    return () => { alive = false }
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- the caller passes the dependencies
  }, key)
  return [data, error]
}
