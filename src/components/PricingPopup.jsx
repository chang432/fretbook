import { useEffect, useRef, useState } from 'react'
import { useAuth, useUser } from '@clerk/react'
import { hasLifetime, startPurchase } from '../utils/purchase.js'

const POLL_MS = 3000

/** Offer the one-time purchase that lifts the saved-sheet limit. */
export default function PricingPopup({ onClose }) {
  const closeButton = useRef(null)
  const { getToken } = useAuth()
  const { user } = useUser()
  const [starting, setStarting] = useState(false)
  // The Stripe page being paid at, once there is one.
  const [checkoutUrl, setCheckoutUrl] = useState(null)
  const [error, setError] = useState('')
  const owned = hasLifetime(user)

  useEffect(() => {
    const previous = document.activeElement
    closeButton.current?.focus()
    return () => previous?.focus()
  }, [])

  // Payment happens in another tab and is recorded by Stripe's webhook, so
  // re-read the user until the purchase shows up.
  useEffect(() => {
    if (!checkoutUrl || owned || !user) return undefined
    const timer = setInterval(() => { user.reload().catch(() => {}) }, POLL_MS)
    return () => clearInterval(timer)
  }, [checkoutUrl, owned, user])

  const buy = async () => {
    setError('')
    setStarting(true)
    // Opened before the request, while the click still allows a new tab. This
    // tab stays put because a saved sheet's edits are not autosaved.
    const tab = window.open('', '_blank')
    if (tab) tab.opener = null
    const result = await startPurchase(getToken)
    setStarting(false)
    if (result.url) {
      if (tab) tab.location.href = result.url
      setCheckoutUrl(result.url)
      return
    }
    tab?.close()
    if (result.owned) await user?.reload().catch(() => {})
    else setError(result.error)
  }

  return (
    <div className="pricing-backdrop" onClick={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section
        className="pricing-popup"
        role="dialog"
        aria-labelledby="pricing-title"
        onKeyDown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); onClose() } }}
      >
        <div className="pricing-heading">
          <h2 id="pricing-title">Unlimited sheets</h2>
          <button ref={closeButton} type="button" onClick={onClose} aria-label="Close">×</button>
        </div>
        <div aria-live="polite">
          {owned ? (
            <p>Thank you! You can now save as many sheets as you like.</p>
          ) : checkoutUrl ? (
            <p>
              Waiting for your payment…{' '}
              <a href={checkoutUrl} target="_blank" rel="noreferrer">Open the checkout page</a>
            </p>
          ) : (
            <>
              <p>Free accounts can save up to 3 sheets. Pay $5 once to save as many as you like, forever.</p>
              <button type="button" className="pricing-buy" onClick={buy} disabled={starting}>
                {starting ? 'Opening checkout…' : 'Pay $5 once'}
              </button>
            </>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      </section>
    </div>
  )
}
