import { countNewPosts, isNewPost, markTabSeen } from '../src/newPosts'

describe('markTabSeen', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  // テストケース: 初めて開くタブ、2回目に開くタブ、別のタブ
  // 期待値: 前回開いた時刻（初回は null）を返し、今回の時刻をタブごとに保存する
  it('returns the previous visit and stores this one per tab', () => {
    expect(markTabSeen(1, new Date('2026-12-01T10:00:00Z'))).toBeNull()
    expect(markTabSeen(1, new Date('2026-12-05T10:00:00Z'))).toBe('2026-12-01T10:00:00.000Z')
    expect(markTabSeen(1, new Date('2026-12-06T10:00:00Z'))).toBe('2026-12-05T10:00:00.000Z')
    expect(markTabSeen(2, new Date('2026-12-06T10:00:00Z'))).toBeNull()
  })

  // テストケース: 保存値が壊れている
  // 期待値: 初回と同じく null を返す
  it('ignores a broken stored value', () => {
    window.localStorage.setItem('insta-curator:tabSeenAt:1', 'broken')
    expect(markTabSeen(1, new Date('2026-12-05T10:00:00Z'))).toBeNull()
  })
})

describe('isNewPost / countNewPosts', () => {
  const posts = [
    { postedAt: '2026-12-05T09:00:00+09:00' },
    { postedAt: '2026-12-04T09:00:00+09:00' },
    { postedAt: '2026-12-03T09:00:00+09:00' },
  ]

  // テストケース: 前回タブを開いた時刻より新しい投稿・古い投稿・同時刻の投稿
  // 期待値: 前回より後に投稿されたものだけが新着
  it('marks posts after the previous visit as new', () => {
    const since = '2026-12-04T00:00:00Z'
    expect(posts.map((post) => isNewPost(post, since))).toEqual([true, false, false])
    expect(isNewPost({ postedAt: '2026-12-04T09:00:00+09:00' }, since)).toBe(false)
    expect(countNewPosts(posts, since)).toBe(1)
  })

  // テストケース: 初めて開いたタブ（前回の時刻がない）
  // 期待値: すべて新着にしない
  it('marks nothing on the first visit', () => {
    expect(countNewPosts(posts, null)).toBe(0)
  })
})
