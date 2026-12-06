import { DtoError } from '../src/dtoGuards'
import { parseSavedList, parseSavedPost } from '../src/savedDto'

const validContent = {
  username: 'ramen_tokyo',
  mediaId: '180001',
  caption: '濃厚煮干し',
  permalink: 'https://www.instagram.com/p/abc/',
  mediaType: 'CAROUSEL_ALBUM',
  mediaUrl: '/api/saved/3/images/cover',
  thumbnailUrl: '',
  videoUrl: '',
  postedAt: '2026-12-05T09:00:00+09:00',
  children: [
    {
      mediaId: 'c1',
      mediaType: 'IMAGE',
      mediaUrl: '/api/saved/3/images/child-0',
      thumbnailUrl: '',
      videoUrl: '',
    },
  ],
  extraction: {
    status: 'ok',
    places: [{ name: '煮干し屋', area: '恵比寿', category: 'ラーメン', confidence: 'high' }],
  },
}

const validSaved = {
  id: 3,
  postId: 10,
  tabId: 1,
  status: 'want',
  memo: '金曜に行く',
  savedAt: '2026-12-05T10:00:00+09:00',
  updatedAt: '2026-12-05T10:00:00+09:00',
  post: validContent,
}

describe('parseSavedPost', () => {
  // テストケース: 元の投稿とタブが残っている保存
  // 期待値: すべての項目をそのまま取り出せる
  it('parses a saved post', () => {
    expect(parseSavedPost(validSaved)).toEqual(validSaved)
  })

  // テストケース: 元の投稿とタブが消え、状態が「済み」の保存
  // 期待値: postId と tabId を null として取り出せる
  it('accepts null postId and tabId', () => {
    const orphan = { ...validSaved, postId: null, tabId: null, status: 'done' }
    expect(parseSavedPost(orphan)).toEqual(orphan)
  })

  // テストケース: 状態が want / done 以外、メモが文字列でない、postId が数値でない、
  //             post がない、post の項目の型が違う保存
  // 期待値: DtoError で拒否する
  it('rejects malformed saved posts', () => {
    const { post: _omitted, ...withoutPost } = validSaved
    for (const invalid of [
      { ...validSaved, status: 'visited' },
      { ...validSaved, memo: null },
      { ...validSaved, postId: '10' },
      withoutPost,
      { ...validSaved, post: { ...validContent, caption: null } },
      { ...validSaved, post: { ...validContent, children: {} } },
      { ...validSaved, post: { ...validContent, extraction: null } },
    ]) {
      expect(() => parseSavedPost(invalid)).toThrow(DtoError)
    }
  })
})

describe('parseSavedList', () => {
  // テストケース: 保存の配列と、配列でないレスポンス
  // 期待値: 配列は順序どおり取り出し、配列でなければ DtoError
  it('parses a list of saved posts', () => {
    const second = { ...validSaved, id: 2 }
    expect(parseSavedList([validSaved, second]).map((saved) => saved.id)).toEqual([3, 2])
    expect(() => parseSavedList({ saved: [] })).toThrow(DtoError)
  })
})
