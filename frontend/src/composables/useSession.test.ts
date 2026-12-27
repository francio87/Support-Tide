import { expect, it, vi } from 'vitest'
import { login } from './useSession'

it('without HTTPS the password never leaves the page', async () => {
  const fetch = vi.fn(async () => Response.json({ code_required: true }))
  vi.stubGlobal('fetch', fetch)
  vi.stubGlobal('window', { isSecureContext: false })
  try {
    await expect(login('anna', 'secret')).rejects.toThrow('Signing in requires HTTPS')
    expect(fetch).not.toHaveBeenCalled()
    vi.stubGlobal('window', { isSecureContext: true })
    expect(await login('anna', 'secret')).toBe(false)
    expect(fetch).toHaveBeenCalledOnce()
  } finally {
    vi.unstubAllGlobals()
  }
})
