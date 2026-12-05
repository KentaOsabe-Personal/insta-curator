import { useState } from 'react'
import CardMedia from './CardMedia'
import { formatRelativeTime } from './formatters'
import { SAVED_STATUS_LABEL } from './savedDto'
import type { SavedPost, SavedStatus } from './savedDto'

export const MEMO_MAX_LENGTH = 200

type Props = {
  saved: SavedPost
  /** 保存したときのタブの名前。タブが消えていれば null。 */
  tabName: string | null
  onUpdate: (patch: Partial<Pick<SavedPost, 'memo' | 'status'>>) => Promise<void>
  onUnsave: () => Promise<void>
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '保存に失敗しました。'
}

const STATUSES: SavedStatus[] = ['want', 'done']

/**
 * 保存一覧のカード。キャプションのハッシュタグとアカウント名は押せなくする
 * （投稿一覧の検索や絞り込みにはつなげない）。
 */
export default function SavedCard({ saved, tabName, onUpdate, onUnsave }: Props) {
  const { post } = saved
  const [expanded, setExpanded] = useState(false)
  const [memoDraft, setMemoDraft] = useState(saved.memo)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // window.confirm はアプリ内ブラウザなどで無効化されていることがあるため、カードの中で確認する。
  const [confirmingUnsave, setConfirmingUnsave] = useState(false)
  const longCaption = post.caption.length > 120
  const memoChanged = memoDraft !== saved.memo

  const run = async (action: () => Promise<void>) => {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="flex h-full flex-col overflow-hidden rounded-xl border border-line bg-panel">
      <div className="relative aspect-square bg-accent-soft">
        <CardMedia post={post} />
        {saved.postId === null && (
          <span className="absolute top-2 left-2 rounded-full bg-black/60 px-2 py-0.5 text-xs text-white">
            取得対象から外れた投稿
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="flex items-baseline justify-between gap-2 text-sm">
          <span className="truncate font-semibold">@{post.username}</span>
          <time dateTime={post.postedAt} className="shrink-0 text-xs text-muted">
            {formatRelativeTime(post.postedAt)}
          </time>
        </div>

        {post.caption ? (
          <p
            className={`text-sm break-words whitespace-pre-wrap ${expanded ? '' : 'line-clamp-4'}`}
          >
            {post.caption}
          </p>
        ) : (
          <p className="text-sm text-muted">（キャプションなし）</p>
        )}

        <div className="flex items-center justify-between text-xs">
          {longCaption ? (
            <button
              type="button"
              onClick={() => setExpanded((value) => !value)}
              aria-expanded={expanded}
              className="text-muted hover:underline"
            >
              {expanded ? '閉じる' : '続きを読む'}
            </button>
          ) : (
            <span />
          )}
          {post.permalink && (
            <a
              href={post.permalink}
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-accent hover:underline"
            >
              Instagram で見る ↗
            </a>
          )}
        </div>

        <div className="mt-auto space-y-2 border-t border-line pt-2">
          <p className="text-xs text-muted">
            {formatRelativeTime(saved.savedAt)}に保存
            {tabName !== null && `・「${tabName}」`}
          </p>

          <form
            onSubmit={(event) => {
              event.preventDefault()
              void run(() => onUpdate({ memo: memoDraft }))
            }}
            className="space-y-1"
          >
            <label className="block text-xs">
              <span className="text-muted">メモ</span>
              <textarea
                value={memoDraft}
                onChange={(event) => setMemoDraft(event.target.value)}
                maxLength={MEMO_MAX_LENGTH}
                rows={2}
                placeholder="誰と行きたいか、欲しいサイズなど"
                className="mt-1 block w-full resize-y rounded-md border border-line px-2 py-1 text-sm"
              />
            </label>
            <div className="flex items-center justify-between text-xs">
              <span className="text-muted">
                {memoDraft.length}/{MEMO_MAX_LENGTH}
              </span>
              {memoChanged && (
                <span className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setMemoDraft(saved.memo)}
                    disabled={busy}
                    className="rounded px-2 py-1 text-muted hover:underline"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    disabled={busy}
                    className="rounded bg-accent px-2 py-1 font-semibold text-white hover:bg-accent-strong disabled:opacity-60"
                  >
                    メモを保存
                  </button>
                </span>
              )}
            </div>
          </form>

          <div className="flex items-center justify-between gap-2 text-xs">
            <div
              role="group"
              aria-label="状態"
              className="flex rounded-full border border-line p-0.5"
            >
              {STATUSES.map((status) => (
                <button
                  key={status}
                  type="button"
                  onClick={() => void run(() => onUpdate({ status }))}
                  disabled={busy || saved.status === status}
                  aria-pressed={saved.status === status}
                  className="rounded-full px-3 py-1 text-muted aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-white disabled:cursor-default"
                >
                  {SAVED_STATUS_LABEL[status]}
                </button>
              ))}
            </div>
            {!confirmingUnsave && (
              <button
                type="button"
                onClick={() => {
                  setError('')
                  setConfirmingUnsave(true)
                }}
                disabled={busy}
                className="text-danger hover:underline"
              >
                解除
              </button>
            )}
          </div>

          {confirmingUnsave && (
            <div role="alert" className="rounded-md bg-danger-soft p-2 text-xs text-danger">
              <p>保存を解除しますか？メモと保存した画像も消えます。</p>
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  onClick={() => void run(onUnsave)}
                  disabled={busy}
                  className="rounded bg-danger px-2 py-1 font-semibold text-white disabled:opacity-60"
                >
                  {busy ? '解除中…' : '解除する'}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmingUnsave(false)}
                  disabled={busy}
                  className="rounded px-2 py-1 text-muted hover:underline"
                >
                  取消
                </button>
              </div>
            </div>
          )}

          {error && (
            <p role="alert" className="text-xs break-words text-danger">
              {error}
            </p>
          )}
        </div>
      </div>
    </article>
  )
}
