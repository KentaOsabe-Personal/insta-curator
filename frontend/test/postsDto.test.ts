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
  videoUrl: '',
  postedAt: '2026-12-05T09:00:00+09:00',
  children: [],
  saved: null,
  extraction: { status: 'pending', places: [] },
}

const validChild = {
  mediaId: 'c1',
  mediaType: 'IMAGE',
  mediaUrl: 'https://cdn.example/c1.jpg',
  thumbnailUrl: '',
  videoUrl: '',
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

  // テストケース: 画像と動画の子メディアを持つカルーセル
  // 期待値: 子メディアを順序どおり取り出せる
  it('parses carousel children', () => {
    const video = {
      mediaId: 'c2',
      mediaType: 'VIDEO',
      mediaUrl: 'https://cdn.example/c2.mp4',
      thumbnailUrl: 'https://cdn.example/c2.jpg',
      videoUrl: '/api/posts/1/videos/c2',
    }
    const carousel = { ...validPost, mediaType: 'CAROUSEL_ALBUM', children: [validChild, video] }
    expect(parsePostsPage({ posts: [carousel], nextCursor: null }).posts[0]?.children).toEqual([
      validChild,
      video,
    ])
  })

  // テストケース: children が配列でない、ない、または子メディアのフィールドの型が違うレスポンス
  // 期待値: DtoError で拒否する
  it('rejects malformed children', () => {
    const page = (post: object) => ({ posts: [post], nextCursor: null })
    const { children: _omitted, ...withoutChildren } = validPost
    expect(() => parsePostsPage(page({ ...validPost, children: {} }))).toThrow(DtoError)
    expect(() => parsePostsPage(page(withoutChildren))).toThrow(DtoError)
    expect(() => parsePostsPage(page({ ...validPost, children: ['c1'] }))).toThrow(DtoError)
    for (const key of ['mediaId', 'mediaType', 'mediaUrl', 'thumbnailUrl', 'videoUrl']) {
      expect(() =>
        parsePostsPage(page({ ...validPost, children: [{ ...validChild, [key]: null }] })),
      ).toThrow(DtoError)
    }
  })
})

describe('parsePostsPage saved', () => {
  const page = (post: object) => ({ posts: [post], nextCursor: null })

  // テストケース: 未保存（null）と保存済み（{ id, hasMemo }）の投稿
  // 期待値: saved をそのまま取り出せる
  it('parses saved marks', () => {
    expect(parsePostsPage(page(validPost)).posts[0]?.saved).toBeNull()
    const saved = { id: 7, hasMemo: true }
    expect(parsePostsPage(page({ ...validPost, saved })).posts[0]?.saved).toEqual(saved)
  })

  // テストケース: saved がない、オブジェクトでない、id や hasMemo の型が違うレスポンス
  // 期待値: DtoError で拒否する
  it('rejects malformed saved marks', () => {
    const { saved: _omitted, ...withoutSaved } = validPost
    expect(() => parsePostsPage(page(withoutSaved))).toThrow(DtoError)
    expect(() => parsePostsPage(page({ ...validPost, saved: 7 }))).toThrow(DtoError)
    expect(() =>
      parsePostsPage(page({ ...validPost, saved: { id: '7', hasMemo: false } })),
    ).toThrow(DtoError)
    expect(() => parsePostsPage(page({ ...validPost, saved: { id: 7, hasMemo: 'yes' } }))).toThrow(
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
