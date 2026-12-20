import { useEffect, useRef, useState } from 'react'
import type { SubmitEvent } from 'react'
import type { Tab } from './tabsDto'

/** タブの追加・名前の変更・削除の確認と、削除できない理由のお知らせ。 */
export type TabDialogState =
  | { kind: 'creating' }
  | { kind: 'renaming'; tab: Tab }
  | { kind: 'confirmingDelete'; tab: Tab }
  | { kind: 'notice'; message: string }

type Props = {
  state: TabDialogState
  onClose: () => void
  onCreate: (name: string) => Promise<void>
  onRename: (tab: Tab, name: string) => Promise<void>
  onDelete: (tab: Tab) => Promise<void>
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '保存に失敗しました。'
}

const TITLES: Record<TabDialogState['kind'], string> = {
  creating: 'タブを追加',
  renaming: 'タブ名を変更',
  confirmingDelete: 'タブを削除',
  notice: 'タブを削除できません',
}

/**
 * タブを操作するダイアログ。タブの行は画面の下部（スマホ）にも固定されるため、
 * スクロールした位置からでも見えるよう、入力欄も確認もページの中ではなくダイアログに出す。
 * スマホでは画面下から出るシート、PC では中央に表示する。
 */
export default function TabDialog({ state, onClose, onCreate, onRename, onDelete }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState(state.kind === 'renaming' ? state.tab.name : '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) {
      dialog.showModal()
    }
  }, [])

  const close = () => {
    if (!saving) {
      onClose()
    }
  }

  const run = async (action: () => Promise<void>) => {
    setSaving(true)
    setError('')
    try {
      await action()
      onClose()
    } catch (caught) {
      setError(errorMessage(caught))
      setSaving(false)
    }
  }

  const handleSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (state.kind === 'confirmingDelete') {
      void run(() => onDelete(state.tab))
      return
    }
    if (state.kind === 'notice') {
      onClose()
      return
    }
    const name = draft.trim()
    if (name === '') {
      setError('タブ名を入力してください。')
      return
    }
    void run(() => (state.kind === 'creating' ? onCreate(name) : onRename(state.tab, name)))
  }

  const submitLabel = {
    creating: saving ? '作成中…' : '作成',
    renaming: saving ? '保存中…' : '変更',
    confirmingDelete: saving ? '削除中…' : '削除する',
    notice: 'OK',
  }[state.kind]

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="tab-dialog-heading"
      onCancel={(event) => {
        // Esc で閉じるとき、保存中なら閉じない。
        event.preventDefault()
        close()
      }}
      onClick={(event) => {
        // 背景（dialog 要素そのもの）のクリックで閉じる。
        if (event.target === event.currentTarget) {
          close()
        }
      }}
      className="mx-auto mt-auto mb-0 w-full max-w-none rounded-t-2xl bg-panel p-0 text-ink backdrop:bg-black/40 md:my-auto md:max-w-sm md:rounded-2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4 p-5">
        <div className="mx-auto h-1 w-10 rounded-full bg-line md:hidden" aria-hidden="true" />
        <h2 id="tab-dialog-heading" className="font-bold">
          {TITLES[state.kind]}
        </h2>

        {(state.kind === 'creating' || state.kind === 'renaming') && (
          <label className="block text-sm">
            <span className="text-muted">
              {state.kind === 'creating' ? '新しいタブの名前' : `「${state.tab.name}」の新しい名前`}
            </span>
            <input
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={state.kind === 'creating' ? 'ファッション など' : ''}
              maxLength={30}
              className="mt-1 w-full rounded-md border border-line px-3 py-2 focus-visible:outline-2 focus-visible:outline-accent"
            />
          </label>
        )}
        {state.kind === 'confirmingDelete' && (
          <p className="text-sm">「{state.tab.name}」タブを削除しますか？</p>
        )}
        {state.kind === 'notice' && <p className="text-sm">{state.message}</p>}

        {error && (
          <p role="alert" className="text-sm wrap-anywhere text-danger">
            {error}
          </p>
        )}

        <div className="flex gap-2">
          {state.kind !== 'notice' && (
            <button
              type="button"
              onClick={close}
              disabled={saving}
              className="flex-1 rounded-md border border-line px-3 py-2 text-sm hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-60"
            >
              キャンセル
            </button>
          )}
          <button
            type="submit"
            disabled={saving}
            className={`flex-1 rounded-md px-3 py-2 text-sm font-semibold text-on-fill focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60 ${
              state.kind === 'confirmingDelete' ? 'bg-danger' : 'bg-accent hover:bg-accent-strong'
            }`}
          >
            {submitLabel}
          </button>
        </div>
      </form>
    </dialog>
  )
}
