import { requestJson } from './httpClient'
import { parseStoryAccounts } from './storiesDto'
import type { StoryAccount } from './storiesDto'

/** 取得する範囲。どちらも省略すると、取得を止めていない全アカウントが対象。 */
export type StoryFetchTarget = { accountId?: number; tabId?: number }

/** Instagram からストーリーを取得する。最近取得したアカウントは、サーバーが飛ばす。 */
export async function fetchStories(target: StoryFetchTarget): Promise<void> {
  await requestJson('/api/stories/fetch', {
    method: 'POST',
    body: { accountId: target.accountId, tabId: target.tabId },
  })
}

/** 取得済みの、公開中のストーリー。 */
export async function listStories(tabId: number, signal?: AbortSignal): Promise<StoryAccount[]> {
  return parseStoryAccounts(await requestJson(`/api/stories?tab=${tabId}`, { signal }))
}
