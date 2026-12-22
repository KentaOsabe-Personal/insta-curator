import {
  currentStory,
  hasUnseenStory,
  isStorySeen,
  loadSeenStories,
  markStorySeen,
  nextStory,
  openStories,
  orderStoryAccounts,
  previousStory,
} from '../src/stories'
import type { SeenStories, StoryPlayback } from '../src/stories'
import type { Story, StoryAccount } from '../src/storiesDto'

const STORAGE_KEY = 'insta-curator:seenStories'
const now = new Date('2026-12-22T12:00:00Z')

function hoursAgo(hours: number): string {
  return new Date(now.getTime() - hours * 60 * 60 * 1000).toISOString()
}

function story(mediaId: string, hours: number): Story {
  return {
    id: 1,
    mediaId,
    caption: '',
    permalink: '',
    mediaType: 'IMAGE',
    mediaUrl: '',
    thumbnailUrl: '',
    videoUrl: '',
    postedAt: hoursAgo(hours),
  }
}

function account(accountId: number, stories: Story[]): StoryAccount {
  return { accountId, username: `user${accountId}`, profilePictureUrl: '', stories }
}

function seenOf(...stories: Story[]): SeenStories {
  return stories.reduce<SeenStories>((seen, item) => markStorySeen(seen, item, now), new Map())
}

/** 次へ（または前へ）進めながら見たストーリーの mediaId。閉じたら「閉じる」を足して終わる。 */
function walk(start: StoryPlayback | null, steps: ('next' | 'previous')[]): string[] {
  let playback = start
  const shown = [playback ? currentStory(playback).story.mediaId : '閉じる']
  for (const step of steps) {
    if (playback === null) {
      break
    }
    playback = step === 'next' ? nextStory(playback) : previousStory(playback)
    shown.push(playback ? currentStory(playback).story.mediaId : '閉じる')
  }
  return shown
}

beforeEach(() => {
  window.localStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('既読の記録', () => {
  const first = story('s1', 5)
  const second = story('s2', 1)

  // テストケース: 1 件を既読にして、読み込み直す
  // 期待値: その 1 件だけが既読のまま残る
  it('remembers each story', () => {
    const seen = markStorySeen(loadSeenStories(now), first, now)
    expect(isStorySeen(seen, first)).toBe(true)
    const reloaded = loadSeenStories(now)
    expect(isStorySeen(reloaded, first)).toBe(true)
    expect(isStorySeen(reloaded, second)).toBe(false)
  })

  // テストケース: 公開から 24 時間が過ぎた記録があるときに、読み込む・別の 1 件を既読にする
  // 期待値: 過ぎた記録は読み込まれず、保存した値からも消える
  it('drops records after 24 hours', () => {
    markStorySeen(new Map(), first, now)
    const later = new Date(now.getTime() + 19 * 60 * 60 * 1000)
    expect(isStorySeen(loadSeenStories(new Date(later.getTime() - 1)), first)).toBe(true)
    expect(isStorySeen(loadSeenStories(later), first)).toBe(false)
    markStorySeen(loadSeenStories(later), second, later)
    expect(window.localStorage.getItem(STORAGE_KEY)).not.toContain('s1')
    expect(isStorySeen(loadSeenStories(later), second)).toBe(true)
  })

  // テストケース: 別の画面（ブラウザのタブ）が、先に別のストーリーを既読にしていた
  // 期待値: その記録を消さずに足す
  it('keeps records written by another window', () => {
    const mine = loadSeenStories(now)
    markStorySeen(new Map(), first, now)
    markStorySeen(mine, second, now)
    const reloaded = loadSeenStories(now)
    expect([first, second].map((item) => isStorySeen(reloaded, item))).toEqual([true, true])
  })

  // テストケース: 保存した値が壊れている（JSON でない、形が違う、値が数値でない）
  // 期待値: 例外にならず、読める記録だけを使う
  it.each(['broken', 'null', '[]', '"text"', '{"s1":"x","s2":null}'])(
    'ignores a broken value: %s',
    (stored) => {
      window.localStorage.setItem(STORAGE_KEY, stored)
      const seen = loadSeenStories(now)
      expect(isStorySeen(seen, first)).toBe(false)
      expect(isStorySeen(markStorySeen(seen, first, now), first)).toBe(true)
    },
  )

  // テストケース: localStorage の読み書きが失敗する
  // 期待値: 例外にならず、開いている間（返した値を持っている間）は既読を覚える
  it('remembers in memory when storage is unavailable', () => {
    const fail = () => {
      throw new Error('storage unavailable')
    }
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(fail)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(fail)
    const seen = markStorySeen(markStorySeen(loadSeenStories(now), first, now), second, now)
    expect([first, second].map((item) => isStorySeen(seen, item))).toEqual([true, true])
  })
})

describe('アイコンの並び順', () => {
  // テストケース: 全部見たアカウント、一部だけ見たアカウント、まだ見ていないアカウントが混ざる
  // 期待値: 未読があるアカウントが先。その中と、全部見たアカウントの中は、いちばん新しいストーリーの新しい順
  it('puts accounts with unseen stories first, newest first', () => {
    const seenNew = account(1, [story('a1', 0.5)])
    const seenOld = account(2, [story('b1', 6)])
    const partly = account(3, [story('c1', 9), story('c2', 3)])
    const unseen = account(4, [story('d1', 8), story('d2', 1)])
    const seen = seenOf(...seenNew.stories, ...seenOld.stories, story('c1', 9))

    const ordered = orderStoryAccounts([seenOld, seenNew, partly, unseen], seen, now)

    expect(ordered.map((item) => item.accountId)).toEqual([4, 3, 1, 2])
    expect(ordered.map((item) => hasUnseenStory(item, seen))).toEqual([true, true, false, false])
  })

  // テストケース: 画面を開いたままにして、一部または全部のストーリーが 24 時間を過ぎた
  // 期待値: 過ぎたストーリーを除き、1 件も残らないアカウントは出さない
  it('leaves out expired stories', () => {
    const ordered = orderStoryAccounts(
      [account(1, [story('a1', 24)]), account(2, [story('b1', 25), story('b2', 23)])],
      new Map(),
      now,
    )
    expect(ordered.map((item) => item.stories.map((s) => s.mediaId))).toEqual([['b2']])
  })
})

describe('見始める位置と移動', () => {
  const a = account(1, [story('a1', 9), story('a2', 8), story('a3', 1)])
  const b = account(2, [story('b1', 7), story('b2', 2)])
  const c = account(3, [story('c1', 6), story('c2', 5)])
  const d = account(4, [story('d1', 4)])

  // テストケース: 途中まで見たアカウント、まだ見ていないアカウント、全部見たアカウントを開く。一覧に無いアカウントを開く
  // 期待値: 最初の未読から始まる。全部見ていれば最初から始まる。無ければ開かない
  it('starts at the first unseen story', () => {
    const seen = seenOf(story('a1', 9), ...c.stories)
    const row = [a, b, c]
    expect(walk(openStories(row, 1, seen), [])).toEqual(['a2'])
    expect(walk(openStories(row, 2, seen), [])).toEqual(['b1'])
    expect(walk(openStories(row, 3, seen), [])).toEqual(['c1'])
    expect(openStories(row, 99, seen)).toBeNull()
  })

  // テストケース: 未読があるアカウントから開いて、最後まで進む
  // 期待値: 未読があるアカウントだけを順に回り、それぞれ最初の未読から始まる。進む先が無くなったら閉じる
  it('goes through accounts with unseen stories only', () => {
    const seen = seenOf(story('b1', 7), ...c.stories)
    expect(
      walk(openStories([a, b, d, c], 1, seen), ['next', 'next', 'next', 'next', 'next']),
    ).toEqual(['a1', 'a2', 'a3', 'b2', 'd1', '閉じる'])
  })

  // テストケース: 全部見たアカウントから開いて、最後まで進む
  // 期待値: 列の次のアカウントへ順に進み、最後まで進んだら閉じる
  it('goes through the rest of the row from a seen account', () => {
    const seen = seenOf(...b.stories, ...c.stories, ...d.stories)
    expect(walk(openStories([a, b, c, d], 3, seen), ['next', 'next', 'next'])).toEqual([
      'c1',
      'c2',
      'd1',
      '閉じる',
    ])
  })

  // テストケース: 次のアカウントへ進んでから、前へ戻り続ける
  // 期待値: 見始めた位置より前の既読のストーリーにも戻れ、アカウントの境目もまたぐ。
  //         最初のアカウントの最初の 1 件では動かない
  it('goes back across accounts and stops at the very first story', () => {
    const seen = seenOf(story('a1', 9), story('a2', 8), story('b1', 7))
    expect(
      walk(openStories([a, b], 1, seen), [
        'next',
        'previous',
        'previous',
        'previous',
        'previous',
        'previous',
      ]),
    ).toEqual(['a3', 'b2', 'b1', 'a3', 'a2', 'a1', 'a1'])
  })

  // テストケース: 見ている間に既読が増えていく（表示するたびに記録する）
  // 期待値: 開いたときの未読で回る先が決まり、戻った先のアカウントが無くならない
  it('keeps the accounts decided when opened', () => {
    let seen: SeenStories = new Map()
    let playback = openStories([d, b], 4, seen)
    for (const step of [nextStory, previousStory]) {
      if (playback === null) {
        throw new Error('閉じてしまった')
      }
      seen = markStorySeen(seen, currentStory(playback).story, now)
      playback = step(playback)
    }
    expect(walk(playback, [])).toEqual(['d1'])
  })
})
