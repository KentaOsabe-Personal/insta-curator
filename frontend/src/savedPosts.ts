import type { SavedMark } from './postsDto'
import type { SavedPost, SavedStatus } from './savedDto'

/** 保存一覧の状態の絞り込み。all は絞り込まない。 */
export type SavedStatusFilter = SavedStatus | 'all'

/**
 * 投稿一覧のカードの ★ で解除する前に、画面の中で確認するか。
 * 手軽に付け外しできるよう、メモを失うときだけ確認する（保存一覧の「解除」はいつも確認する）。
 */
export function needsUnsaveConfirm(saved: Pick<SavedMark, 'hasMemo'>): boolean {
  return saved.hasMemo
}

/** 状態を変えた保存を、絞り込み中の保存一覧に残すか。 */
export function keepsInSavedList(status: SavedStatus, filter: SavedStatusFilter): boolean {
  return filter === 'all' || filter === status
}

/** 保存から、投稿一覧のカードに付ける印を作る。 */
export function toSavedMark(saved: Pick<SavedPost, 'id' | 'memo'>): SavedMark {
  return { id: saved.id, hasMemo: saved.memo !== '' }
}
