import type { Story, StoryAccount } from './storiesDto'

/** 既読のストーリー。mediaId と、記録を消す時期を決めるための投稿日時（ミリ秒）。 */
export type SeenStories = ReadonlyMap<string, number>

const STORAGE_KEY = 'insta-curator:seenStories'
/** ストーリーが公開されている時間。 */
const STORY_LIFETIME = 24 * 60 * 60 * 1000

function isPublished(postedAt: number, now: Date): boolean {
  return now.getTime() - postedAt < STORY_LIFETIME
}

/** この端末（ブラウザ）で見たストーリーを読み込む。公開から 24 時間を過ぎた記録と、壊れた記録は除く。 */
export function loadSeenStories(now: Date = new Date()): SeenStories {
  try {
    const stored: unknown = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}')
    if (typeof stored !== 'object' || stored === null) {
      return new Map()
    }
    return new Map(
      Object.entries(stored).filter(
        (entry): entry is [string, number] =>
          typeof entry[1] === 'number' && isPublished(entry[1], now),
      ),
    )
  } catch {
    // 読めない環境では、開いている間だけ覚える。
    return new Map()
  }
}

/** 1 件を既読にした記録を返し、端末にも保存する。保存できないときは、返した値だけが頼りになる。 */
export function markStorySeen(
  seen: SeenStories,
  story: Story,
  now: Date = new Date(),
): SeenStories {
  // ほかの画面（ブラウザのタブ）が書いた記録を消さないように、読み直してから足す。
  const merged = new Map([...loadSeenStories(now), ...seen])
  merged.set(story.mediaId, Date.parse(story.postedAt))
  const next = new Map([...merged].filter(([, postedAt]) => isPublished(postedAt, now)))
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(Object.fromEntries(next)))
  } catch {
    // 保存できなくても、開いている間は返した値で覚えていられるので無視する。
  }
  return next
}

export function isStorySeen(seen: SeenStories, story: Story): boolean {
  return seen.has(story.mediaId)
}

export function hasUnseenStory(account: StoryAccount, seen: SeenStories): boolean {
  return account.stories.some((story) => !isStorySeen(seen, story))
}

/**
 * アイコンの列に出すアカウントを、出す順に並べる。未読があるアカウントが先で、その中では新しい
 * ストーリーがあるアカウントが先。開いたままの画面で 24 時間を過ぎたストーリーは除く。
 */
export function orderStoryAccounts(
  accounts: StoryAccount[],
  seen: SeenStories,
  now: Date = new Date(),
): StoryAccount[] {
  return accounts
    .map((account) => ({
      ...account,
      stories: account.stories.filter((story) => isPublished(Date.parse(story.postedAt), now)),
    }))
    .filter((account) => account.stories.length > 0)
    .map((account) => ({
      account,
      unseen: hasUnseenStory(account, seen),
      newest: Math.max(...account.stories.map((story) => Date.parse(story.postedAt))),
    }))
    .sort((a, b) => Number(b.unseen) - Number(a.unseen) || b.newest - a.newest)
    .map(({ account }) => account)
}

/**
 * 見る画面の、いまの位置。回るアカウントと、それぞれの見始める位置は、開いたときの既読で決めて
 * 変えない（見るたびに既読が増えるので、その都度決めると、戻る先のアカウントが無くなる）。
 */
export type StoryPlayback = {
  /** 回るアカウントを、回る順に。startIndex は、次のアカウントへ進んだときに見始める位置。 */
  entries: { account: StoryAccount; startIndex: number }[]
  entryIndex: number
  storyIndex: number
}

/**
 * 列（orderStoryAccounts の結果）のアカウントを開く。未読があれば最初の未読から、全部見ていれば
 * 最初から始める。未読があるアカウントから開いたときは、未読があるアカウントだけを回る。
 */
export function openStories(
  row: StoryAccount[],
  accountId: number,
  seen: SeenStories,
): StoryPlayback | null {
  const opened = row.find((account) => account.accountId === accountId)
  if (!opened) {
    return null
  }
  const unseenOnly = hasUnseenStory(opened, seen)
  const entries = row
    .filter((account) => !unseenOnly || hasUnseenStory(account, seen))
    .map((account) => ({
      account,
      startIndex: Math.max(
        account.stories.findIndex((story) => !isStorySeen(seen, story)),
        0,
      ),
    }))
  return moveToEntry(
    entries,
    entries.findIndex((entry) => entry.account === opened),
  )
}

/** entryIndex のアカウントの、見始める位置へ移る。アカウントが無ければ null。 */
function moveToEntry(entries: StoryPlayback['entries'], entryIndex: number): StoryPlayback | null {
  const entry = entries[entryIndex]
  return entry ? { entries, entryIndex, storyIndex: entry.startIndex } : null
}

export function currentStory(playback: StoryPlayback): { account: StoryAccount; story: Story } {
  const account = playback.entries[playback.entryIndex]?.account
  const story = account?.stories[playback.storyIndex]
  if (!account || !story) {
    throw new Error('ストーリーの位置が範囲の外です。')
  }
  return { account, story }
}

/** 次のストーリー。アカウントの最後なら、次のアカウントへ進む。進む先が無ければ null。 */
export function nextStory(playback: StoryPlayback): StoryPlayback | null {
  if (playback.storyIndex + 1 < currentStory(playback).account.stories.length) {
    return { ...playback, storyIndex: playback.storyIndex + 1 }
  }
  return moveToEntry(playback.entries, playback.entryIndex + 1)
}

/** 前のストーリー。アカウントの最初なら、前のアカウントの最後へ戻る。戻る先が無ければ動かない。 */
export function previousStory(playback: StoryPlayback): StoryPlayback {
  if (playback.storyIndex > 0) {
    return { ...playback, storyIndex: playback.storyIndex - 1 }
  }
  const previous = playback.entries[playback.entryIndex - 1]
  if (!previous) {
    return playback
  }
  return {
    ...playback,
    entryIndex: playback.entryIndex - 1,
    storyIndex: previous.account.stories.length - 1,
  }
}
