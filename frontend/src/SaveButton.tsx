import { useState } from 'react'
import type { SavedMark } from './postsDto'
import { needsUnsaveConfirm } from './savedPosts'
import UnsaveConfirm from './UnsaveConfirm'

type Props = {
  saved: SavedMark | null
  onSave: () => Promise<void>
  onUnsave: () => Promise<void>
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '保存に失敗しました。'
}

/** 投稿一覧のカードの ☆／★。メモのある保存を外すときだけ、画面の中で確認する。 */
export default function SaveButton({ saved, onSave, onUnsave }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState(false)

  const run = async (action: () => Promise<void>) => {
    setBusy(true)
    setError('')
    try {
      await action()
      setConfirming(false)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const toggle = () => {
    if (saved === null) {
      void run(onSave)
    } else if (needsUnsaveConfirm(saved)) {
      setError('')
      setConfirming(true)
    } else {
      void run(onUnsave)
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={toggle}
        disabled={busy || confirming}
        aria-pressed={saved !== null}
        aria-label={saved === null ? '保存' : '保存を解除'}
        title={saved === null ? '保存' : '保存を解除'}
        className="-my-1 grid size-8 shrink-0 place-items-center rounded-full text-xl leading-none text-accent hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-wait disabled:opacity-50"
      >
        <span aria-hidden="true">{saved === null ? '☆' : '★'}</span>
      </button>
      {(confirming || error) && (
        <div
          role="alert"
          className="col-span-full rounded-md bg-danger-soft p-2 text-xs wrap-anywhere text-danger"
        >
          {confirming && (
            <UnsaveConfirm
              message="メモを書いた保存です。保存を解除すると、メモも消えます。"
              busy={busy}
              onConfirm={() => void run(onUnsave)}
              onCancel={() => setConfirming(false)}
            />
          )}
          {error && <p className={confirming ? 'mt-1' : ''}>{error}</p>}
        </div>
      )}
    </>
  )
}
