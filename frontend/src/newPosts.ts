import type { Post } from './postsDto'

const STORAGE_KEY_PREFIX = 'insta-curator:tabSeenAt:'

/**
 * タブを開いたことを記録し、前回開いた時刻（初めてなら null）を返す。
 * 新着は「前回タブを開いたあとに投稿されたもの」とし、端末（ブラウザ）ごとに記録する。
 */
export function markTabSeen(tabId: number, now: Date = new Date()): string | null {
  const key = `${STORAGE_KEY_PREFIX}${tabId}`
  try {
    const stored = window.localStorage.getItem(key)
    window.localStorage.setItem(key, now.toISOString())
    return stored !== null && !Number.isNaN(Date.parse(stored)) ? stored : null
  } catch {
    // 保存できない環境では新着を出さないだけなので無視する。
    return null
  }
}

/** 前回タブを開いた時刻より後に投稿されたか。初めて開いたタブでは新着にしない。 */
export function isNewPost(post: Pick<Post, 'postedAt'>, since: string | null): boolean {
  if (since === null) {
    return false
  }
  return Date.parse(post.postedAt) > Date.parse(since)
}

export function countNewPosts(posts: Pick<Post, 'postedAt'>[], since: string | null): number {
  return posts.filter((post) => isNewPost(post, since)).length
}
