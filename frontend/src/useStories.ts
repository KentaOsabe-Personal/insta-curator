import { useCallback, useEffect, useRef, useState } from 'react'
import { loadSeenStories, markStorySeen } from './stories'
import type { SeenStories } from './stories'
import { fetchStories, listStories } from './storiesApi'
import type { StoryFetchTarget } from './storiesApi'
import type { Story, StoryAccount } from './storiesDto'

type LoadedStories = { tabId: number; accounts: StoryAccount[] }

/**
 * 表示中のタブのストーリーと、既読の記録。postsVersion が変わったとき（投稿の取得、アカウントの
 * 停止・再開・追加・削除のあと）にも読み込み直す。
 *
 * ストーリーが取れなくても投稿は今までどおり使えるので、失敗はどれも画面に出さない。
 */
export function useStories(tabId: number | null, postsVersion: number) {
  const [loaded, setLoaded] = useState<LoadedStories | null>(null)
  const [fetchedVersion, setFetchedVersion] = useState(0)
  const [seen, setSeen] = useState<SeenStories>(() => loadSeenStories())
  // markSeen を作り直さずに、続けて見たときも最新の記録に足すため、state とは別にも持つ。
  const seenRef = useRef(seen)
  const lastFetchRef = useRef<Promise<void>>(Promise.resolve())

  useEffect(() => {
    if (tabId === null) {
      return
    }
    const controller = new AbortController()
    listStories(tabId, controller.signal)
      .then((accounts) => {
        // 応答の処理中に別のタブへ切り替えていたら、古いタブの結果は捨てる。
        if (!controller.signal.aborted) {
          setLoaded({ tabId, accounts })
        }
      })
      .catch(() => {
        // 前に読み込めたものを出し続ける。
      })
    return () => controller.abort()
  }, [tabId, postsVersion, fetchedVersion])

  /**
   * ストーリーを裏で取得し、終わったら読み込み直す。先の取得が終わっていなければ、そのあとに続ける。
   * 範囲が違うことがあるので（起動時の取得の間に登録したアカウントなど）、重なっても捨てない。
   */
  const refreshStories = useCallback((target: StoryFetchTarget) => {
    lastFetchRef.current = lastFetchRef.current
      .then(() => fetchStories(target))
      .catch(() => {
        // 取得の途中まで進んでいることもあるので、失敗しても読み込み直す。
      })
      .then(() => setFetchedVersion((version) => version + 1))
  }, [])

  const markSeen = useCallback((story: Story) => {
    seenRef.current = markStorySeen(seenRef.current, story)
    setSeen(seenRef.current)
  }, [])

  return {
    storyAccounts: loaded !== null && loaded.tabId === tabId ? loaded.accounts : [],
    seenStories: seen,
    markStorySeen: markSeen,
    refreshStories,
  }
}
