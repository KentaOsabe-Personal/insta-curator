import { DtoError } from '../src/dtoGuards'
import { parsePostsPage, splitHashtags } from '../src/postsDto'

const validPost = {
  id: 1,
  accountId: 2,
  username: 'ramen_tokyo',
  mediaId: '180001',
  caption: '濃厚煮干し',
  permalink: '',
  mediaType: 'IMAGE',
  mediaUrl: '',
  thumbnailUrl: '',
  postedAt: '2026-12-05T09:00:00+09:00',
}

describe('parsePostsPage', () => {
  // テストケース: 続きがあるページ・最後のページを検証する
  // 期待値: 投稿と nextCursor（最後は null）を取り出せる
  it('parses posts and the next cursor', () => {
    expect(parsePostsPage({ posts: [validPost], nextCursor: 'c1' })).toEqual({
      posts: [validPost],
      nextCursor: 'c1',
    })
    expect(parsePostsPage({ posts: [], nextCursor: null }).nextCursor).toBeNull()
  })

  // テストケース: nextCursor や投稿の型が不正なレスポンス
  // 期待値: DtoError で拒否する
  it('rejects malformed pages', () => {
    expect(() => parsePostsPage({ posts: [], nextCursor: 1 })).toThrow(DtoError)
    expect(() => parsePostsPage({ posts: [{ ...validPost, id: '1' }], nextCursor: null })).toThrow(
      DtoError,
    )
  })
})

describe('splitHashtags', () => {
  // テストケース: 日本語・英数字のハッシュタグと通常の文字列が混ざったキャプション
  // 期待値: ハッシュタグとそれ以外に分かれ、つなげると元に戻る
  it('splits hashtags from text', () => {
    const caption = '西荻窪の町中華。#町中華 #ramen_tokyo\n餃子#餃子!'
    const parts = splitHashtags(caption)
    expect(parts.filter((part) => part.hashtag).map((part) => part.text)).toEqual([
      '#町中華',
      '#ramen_tokyo',
      '#餃子',
    ])
    expect(parts.map((part) => part.text).join('')).toBe(caption)
  })

  // テストケース: ハッシュタグがない、または # だけのキャプション
  // 期待値: 全体を1つの通常の文字列として返す
  it('returns plain text when there is no hashtag', () => {
    expect(splitHashtags('つけ麺 # のみ')).toEqual([{ text: 'つけ麺 # のみ', hashtag: false }])
    expect(splitHashtags('')).toEqual([])
  })
})
