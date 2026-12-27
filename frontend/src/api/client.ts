import { t } from '@/i18n'

export type Params = Record<string, string | number | number[] | null | undefined>

/** "?a=1&agents=1,2", without the empty parameters. */
export function queryString(params: Params): string {
  const entries = Object.entries(params).filter(([, v]) => v != null && String(v) !== '').map(([k, v]) => [k, String(v)])
  return entries.length ? `?${new URLSearchParams(entries)}` : ''
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

/** The server answers {code, message, params}: the message is in English and also covers a code without a translation. */
function errorText(detail: any): string | undefined {
  if (!detail || typeof detail === 'string') return detail || undefined
  return t.errors[detail.code]?.(detail.params) ?? detail.message ?? JSON.stringify(detail)
}

/** Relative path ("api/..."), so the app also works under a subpath of the proxy. */
export async function api<T>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  if (init.method === 'DELETE') headers['X-Requested-With'] = 'support-tide' // required by the backend against CSRF
  let resp: Response
  try {
    resp = await fetch(path, {
      method: init.method, headers, signal: init.signal,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    })
  } catch (e) {
    if (init.signal?.aborted) throw e
    throw new Error(t.queries.unreachable)
  }
  if (!resp.ok) {
    const detail = await resp.json().then((b) => b?.detail, () => null)
    throw new ApiError(errorText(detail) ?? `${resp.status} ${resp.statusText}`, resp.status)
  }
  return (resp.status === 204 ? null : await resp.json()) as T
}
