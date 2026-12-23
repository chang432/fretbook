import { useState } from 'react'
import Popover from './Popover.jsx'
import { SHEET_NAME } from '../utils/files.js'
import { followSheetLink, sheetPath } from '../utils/route.js'

const MODES = {
  save: { label: 'Save', busy: 'Saving…', done: 'Saved.' },
  update: { label: 'Update', busy: 'Updating…', done: 'Updated.', warning: 'This replaces the saved sheet.' },
  delete: { label: 'Delete', busy: 'Deleting…', done: 'Deleted.', warning: 'This permanently deletes the saved sheet.' },
}

/**
 * The panel under Save, Update and Delete: what is about to happen, and the
 * button that does it. Save names the sheet after its title on the main
 * screen, so there is nothing to type here.
 */
export default function SaveMenu({ anchor, mode = 'save', saved = null, slug: titleSlug = '', onClose, onWrite, onOpen }) {
  const words = MODES[mode]
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [written, setWritten] = useState(null)
  const slug = mode === 'save' ? titleSlug : saved
  const ready = mode !== 'save' || SHEET_NAME.test(slug)

  const submit = async (event) => {
    event.preventDefault()
    if (busy || !ready) return
    setBusy(true)
    setError('')
    const result = await onWrite(slug)
    setBusy(false)
    if (result.ok) setWritten(result.sheet ?? { slug })
    else setError(result.error)
  }

  return (
    <Popover anchor={anchor} className="save-menu" label={words.label} onClose={onClose}>
      {written ? (
        <>
          <p className="save-done">{words.done}</p>
          {mode !== 'delete' && <a href={sheetPath(written.slug)} onClick={(event) => followSheetLink(event, onOpen, written.slug)}>Open saved sheet</a>}
        </>
      ) : (
        <form onSubmit={submit}>
          {mode === 'save' && <p className="save-confirm">Save current sheet as '{slug}'?</p>}
          {words.warning && <p className="save-hint">{words.warning}</p>}
          <button type="submit" className={mode === 'delete' ? 'danger' : ''} disabled={busy || !ready}>{busy ? words.busy : words.label}</button>
          {error && <p className="save-error" role="alert">{error}</p>}
        </form>
      )}
    </Popover>
  )
}
