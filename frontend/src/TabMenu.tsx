import { useLayoutEffect, useRef } from 'react'
import type { Tab } from './tabsDto'

type Rect = { top: number; bottom: number; left: number }
type Size = { width: number; height: number }

// メニューと画面の端・タブとの間に空ける幅（px）
const MARGIN = 8

/**
 * タブのメニューを出す位置。タブが画面の下半分にあれば（スマホの下部のタブ）タブの上に、
 * そうでなければ（PC の上部のタブ）タブの下に出し、左右は画面からはみ出さないように寄せる。
 */
export function placeMenu(anchor: Rect, menu: Size, viewport: Size): { top: number; left: number } {
  const above = anchor.top > viewport.height / 2
  const top = above ? anchor.top - menu.height - MARGIN : anchor.bottom + MARGIN
  const maxLeft = viewport.width - menu.width - MARGIN
  const left = Math.max(MARGIN, Math.min(anchor.left, maxLeft))
  return { top: Math.max(MARGIN, top), left }
}

type Props = {
  tab: Tab
  anchor: Rect
  onRename: () => void
  onDelete: () => void
  onClose: () => void
}

/** タブを右クリック（スマホは長押し）したときに、そのタブの近くに出すメニュー。 */
export default function TabMenu({ tab, anchor, onRename, onDelete, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  // 長押しで開いたとき、指を離したときのクリックが背景に当たってすぐ閉じないよう、
  // メニューを開いてから背景を押し直したときだけ閉じる。
  const pressedSinceOpenRef = useRef(false)

  useLayoutEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) {
      return
    }
    if (!dialog.open) {
      dialog.showModal()
    }
    const { width, height } = dialog.getBoundingClientRect()
    const position = placeMenu(
      anchor,
      { width, height },
      { width: window.innerWidth, height: window.innerHeight },
    )
    dialog.style.top = `${position.top}px`
    dialog.style.left = `${position.left}px`
  }, [anchor])

  const itemClass =
    'block w-full px-4 py-2.5 text-left text-sm hover:bg-accent-soft focus-visible:bg-accent-soft focus-visible:outline-none'

  return (
    <dialog
      ref={dialogRef}
      aria-label={`「${tab.name}」タブの操作`}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onPointerDown={() => {
        pressedSinceOpenRef.current = true
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget && pressedSinceOpenRef.current) {
          onClose()
        }
      }}
      className="fixed right-auto bottom-auto m-0 w-48 overflow-hidden rounded-xl border border-line bg-panel p-0 py-1 text-ink shadow-lg backdrop:bg-black/10"
    >
      <p className="truncate px-4 pt-1.5 pb-1 text-xs text-muted">「{tab.name}」</p>
      <button type="button" onClick={onRename} className={itemClass}>
        タブ名を変更
      </button>
      <button type="button" onClick={onDelete} className={`${itemClass} text-danger`}>
        タブを削除
      </button>
    </dialog>
  )
}
