import { requestJson } from './httpClient'
import { parsePostsPage } from './postsDto'
import type { PostsPage } from './postsDto'

export type PostsQuery = {
  tabId: number
  accountId: number | null
  /** キャプションの検索語。空文字なら絞り込まない。 */
  query: string
  /** 続きを読み込むときに、前のページの nextCursor を渡す。 */
  before?: string | null
  /** 1 回に読み込む件数（サーバーの既定は 60、最大 200）。 */
  limit?: number
}

export async function listPosts(params: PostsQuery, signal?: AbortSignal): Promise<PostsPage> {
  const search = new URLSearchParams({ tab: String(params.tabId) })
  if (params.accountId !== null) {
    search.set('account', String(params.accountId))
  }
  if (params.query.trim() !== '') {
    search.set('q', params.query.trim())
  }
  if (params.before) {
    search.set('before', params.before)
  }
  if (params.limit !== undefined) {
    search.set('limit', String(params.limit))
  }
  return parsePostsPage(await requestJson(`/api/posts?${search.toString()}`, { signal }))
}
