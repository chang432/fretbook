/**
 * Where Stripe sends its tab afterwards. Deliberately not the editor: the tab
 * that started the purchase still has the sheet open and may hold unsaved work.
 */
export default function PurchaseReturn({ paid }) {
  return (
    <div className="app">
      <h1>{paid ? 'Thank you!' : 'Checkout cancelled'}</h1>
      <p>
        {paid ? 'Your payment went through.' : 'You have not been charged.'}{' '}
        You can close this tab and go back to your sheet.
      </p>
    </div>
  )
}
