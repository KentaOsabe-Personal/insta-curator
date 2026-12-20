type Props = {
  message: string
  busy: boolean
  onConfirm: () => void
  onCancel: () => void
}

/**
 * 保存を解除する前の、画面の中の確認。
 * window.confirm はアプリ内ブラウザなどで無効化されていることがあるため使わない。
 */
export default function UnsaveConfirm({ message, busy, onConfirm, onCancel }: Props) {
  return (
    <>
      <p>{message}</p>
      <div className="mt-2 flex gap-2">
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy}
          className="rounded bg-danger px-2 py-1 font-semibold text-on-fill disabled:opacity-60"
        >
          {busy ? '解除中…' : '解除する'}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded px-2 py-1 text-muted hover:underline"
        >
          取消
        </button>
      </div>
    </>
  )
}
