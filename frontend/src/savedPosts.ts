import type { SavedMark } from './postsDto'
import type { SavedPost, SavedStatus } from './savedDto'

/** 保存を解除する場所。投稿一覧のカードの ★ か、保存一覧の「解除」。 */
export type UnsaveSource = 'feed' | 'savedList'

/** 保存一覧の状態の絞り込み。all は絞り込まない。 */
export type SavedStatusFilter = SavedStatus | 'all'

/**
 * 解除する前に画面の中で確認するか。
 * 投稿一覧の ★ は手軽に付け外しできるよう、メモを失うときだけ確認する。
 * 保存一覧の「解除」は整理のための取り消せない操作なので、いつも確認する。
 */
export function needsUnsaveConfirm(
  saved: Pick<SavedMark, 'hasMemo'>,
  source: UnsaveSource,
): boolean {
  return source === 'savedList' || saved.hasMemo
}

/** 状態を変えた保存を、絞り込み中の保存一覧に残すか。 */
export function keepsInSavedList(status: SavedStatus, filter: SavedStatusFilter): boolean {
  return filter === 'all' || filter === status
}

/** 保存から、投稿一覧のカードに付ける印を作る。 */
export function toSavedMark(saved: Pick<SavedPost, 'id' | 'memo'>): SavedMark {
  return { id: saved.id, hasMemo: saved.memo !== '' }
}
