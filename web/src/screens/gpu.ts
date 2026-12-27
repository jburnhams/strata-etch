// Whether this browser can draw the looks itself. Where it can, the server is never asked for their stills.
import { useEffect, useState } from 'react'

type Gpu = { requestAdapter: () => Promise<unknown> }

async function hasAdapter(): Promise<boolean> {
  const gpu = (navigator as Navigator & { gpu?: Gpu }).gpu
  try {
    return Boolean(await gpu?.requestAdapter())
  } catch {
    return false
  }
}

/** Undefined until the browser has answered. */
export function useGpu(): boolean | undefined {
  const [has, setHas] = useState<boolean>()
  useEffect(() => {
    void hasAdapter().then(setHas)
  }, [])
  return has
}
