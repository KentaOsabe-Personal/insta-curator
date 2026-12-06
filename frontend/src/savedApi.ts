import { requestJson } from './httpClient'
import { parseSavedList, parseSavedPost } from './savedDto'
import type { SavedPatch, SavedPost } from './savedDto'
import type { SavedStatusFilter } from './savedPosts'

export type SavedQuery = {
  /** 保存したときのタブ。null なら絞り込まない。 */
  tabId: number | null
  status: SavedStatusFilter
  /** 検索語。キャプションと、抽出した場所の名前・エリア・ジャンルに当たる。空なら絞り込まない。 */
  query: string
}

export async function listSaved(params: SavedQuery, signal?: AbortSignal): Promise<SavedPost[]> {
  const search = new URLSearchParams()
  if (params.tabId !== null) {
    search.set('tab', String(params.tabId))
  }
  if (params.status !== 'all') {
    search.set('status', params.status)
  }
  if (params.query.trim() !== '') {
    search.set('q', params.query.trim())
  }
  const query = search.toString()
  return parseSavedList(await requestJson(`/api/saved${query ? `?${query}` : ''}`, { signal }))
}

/** 投稿を保存する。サーバーが画像をダウンロードし終えてから返る。 */
export async function savePost(postId: number, tabId: number): Promise<SavedPost> {
  return parseSavedPost(
    await requestJson('/api/saved', { method: 'POST', body: { postId, tabId } }),
  )
}

export async function updateSaved(id: number, patch: SavedPatch): Promise<SavedPost> {
  return parseSavedPost(await requestJson(`/api/saved/${id}`, { method: 'PATCH', body: patch }))
}

/** 保存を解除する。ダウンロードした画像も消える。 */
export async function deleteSaved(id: number): Promise<void> {
  await requestJson(`/api/saved/${id}`, { method: 'DELETE' })
}
