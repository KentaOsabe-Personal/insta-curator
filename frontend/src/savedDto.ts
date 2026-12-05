import {
  DtoError,
  asArray,
  asRecord,
  readNullableNumber,
  readNumber,
  readString,
} from './dtoGuards'
import { parsePostContent } from './postsDto'
import type { PostContent } from './postsDto'

/** 保存の状態。want は「気になる」、done は「済み」。 */
export type SavedStatus = 'want' | 'done'

export const SAVED_STATUS_LABEL: Record<SavedStatus, string> = {
  want: '気になる',
  done: '済み',
}

export type SavedPost = {
  id: number
  /** 元の投稿。取得の対象から外れて消えていれば null。 */
  postId: number | null
  /** 保存したときのタブ。タブが消えていれば null。 */
  tabId: number | null
  status: SavedStatus
  memo: string
  savedAt: string
  updatedAt: string
  /** 表示する中身。画像はダウンロードしたものを優先し、なければ空文字（プレースホルダー）。 */
  post: PostContent
}

/** 保存一覧で変えられる項目。 */
export type SavedPatch = Partial<Pick<SavedPost, 'memo' | 'status'>>

function readStatus(record: Record<string, unknown>): SavedStatus {
  const status = readString(record, 'status')
  if (status !== 'want' && status !== 'done') {
    throw new DtoError('status が want / done ではありません')
  }
  return status
}

export function parseSavedPost(value: unknown): SavedPost {
  const record = asRecord(value, 'saved post')
  return {
    id: readNumber(record, 'id'),
    postId: readNullableNumber(record, 'postId'),
    tabId: readNullableNumber(record, 'tabId'),
    status: readStatus(record),
    memo: readString(record, 'memo'),
    savedAt: readString(record, 'savedAt'),
    updatedAt: readString(record, 'updatedAt'),
    post: parsePostContent(record.post),
  }
}

export function parseSavedList(value: unknown): SavedPost[] {
  return asArray(value, 'saved posts').map(parseSavedPost)
}
