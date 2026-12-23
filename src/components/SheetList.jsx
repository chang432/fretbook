import { useEffect, useState } from 'react'
import { useAuth } from '@clerk/react'
import Popover from './Popover.jsx'
import { fetchSheetList } from '../utils/savedSheets.js'
import { followSheetLink, sheetPath } from '../utils/route.js'

/** Browse saved sheets from the editor, or leave them for a blank one. */
export default function SheetList({ anchor, onClose, onOpen, onNew }) {
  const { isSignedIn, getToken } = useAuth()
  const [sheets, setSheets] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    if (!isSignedIn) return undefined
    fetchSheetList(getToken).then((list) => {
      if (active) setSheets(list)
    }).catch(() => { if (active) setError('Could not load your saved sheets.') })
    return () => { active = false }
  }, [isSignedIn, getToken])

  return (
    <Popover anchor={anchor} className="sheet-picker" label="Saved sheets" onClose={onClose} centered>
      <h2>Saved sheets</h2>
      {isSignedIn && !error && sheets === null && <p className="sheet-list-message">Loading…</p>}
      {error && <p role="alert">{error}</p>}
      {sheets?.length === 0 && <p className="sheet-list-message">No saved sheets yet.</p>}
      {sheets?.length > 0 && (
        <ul className="sheet-list">
          {sheets.map(({ slug }) => (
            <li key={slug}>
              <a href={sheetPath(slug)} className="sheet-list-link" onClick={(event) => followSheetLink(event, onOpen, slug)}>
                <span className="sheet-list-slug">{slug}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="sheet-list-new" onClick={onNew}>
        + New sheet
      </button>
    </Popover>
  )
}
