import { authHeaders } from './savedSheets.js'

/** Whether Clerk's record of the user carries the one-time purchase. */
export const hasLifetime = (user) => user?.publicMetadata?.plan === 'lifetime'

/** Start a checkout: `{ url }` to pay at, `{ owned: true }`, or `{ error }`. */
export async function startPurchase(getToken) {
  try {
    const response = await fetch('/api/purchase', { method: 'POST', headers: await authHeaders(getToken) })
    if (response.ok) return await response.json()
  } catch { /* Use the message below. */ }
  return { error: 'Checkout could not be started. Please try again.' }
}
