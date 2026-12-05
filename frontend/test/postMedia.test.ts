import { postMediaView, sliderIndexAt, sliderPositionLabel } from '../src/postMedia'
import type { ChildMedia, Post } from '../src/postsDto'

const base: Post = {
  id: 1,
  accountId: 1,
  username: 'a',
  mediaId: 'm',
  caption: '',
  permalink: '',
  mediaType: 'CAROUSEL_ALBUM',
  mediaUrl: 'https://cdn.example/cover.jpg',
  thumbnailUrl: '',
  postedAt: '2026-12-05T00:00:00Z',
  children: [],
}

function child(mediaId: string, overrides: Partial<ChildMedia> = {}): ChildMedia {
  return {
    mediaId,
    mediaType: 'IMAGE',
    mediaUrl: `https://cdn.example/${mediaId}.jpg`,
    thumbnailUrl: '',
    ...overrides,
  }
}

describe('postMediaView', () => {
  // テストケース: 子メディアのないカルーセル・画像・動画の投稿
  // 期待値: 親の画像を 1 枚で表示し、右上のラベルは今までどおり（カルーセルは「複数枚」、動画は「動画」）
  it('shows the post itself when there are no children', () => {
    expect(postMediaView(base)).toEqual({
      kind: 'single',
      image: { key: 'm', imageUrl: 'https://cdn.example/cover.jpg', showVideoLabel: false },
      badge: '複数枚',
    })
    expect(postMediaView({ ...base, mediaType: 'IMAGE' })).toEqual({
      kind: 'single',
      image: { key: 'm', imageUrl: 'https://cdn.example/cover.jpg', showVideoLabel: false },
      badge: null,
    })
    expect(
      postMediaView({
        ...base,
        mediaType: 'VIDEO',
        mediaUrl: 'https://cdn.example/v.mp4',
        thumbnailUrl: 'https://cdn.example/v.jpg',
      }),
    ).toEqual({
      kind: 'single',
      image: { key: 'm', imageUrl: 'https://cdn.example/v.jpg', showVideoLabel: false },
      badge: '動画',
    })
  })

  // テストケース: 子メディアが 1 件だけのカルーセル
  // 期待値: その子メディアを 1 枚の画像として表示し、右上は「複数枚」のまま
  it('shows a single child as a plain image', () => {
    expect(postMediaView({ ...base, children: [child('c1')] })).toEqual({
      kind: 'single',
      image: { key: 'c1', imageUrl: 'https://cdn.example/c1.jpg', showVideoLabel: false },
      badge: '複数枚',
    })
  })

  // テストケース: 画像・動画・URL が空の子メディアを持つカルーセル
  // 期待値: 親の画像を使わず子メディアだけでスライダーを作り、動画はサムネイルと「動画」ラベル、
  //         URL が空の子メディアは空文字（プレースホルダー）になる
  it('builds images from children only', () => {
    const view = postMediaView({
      ...base,
      children: [
        child('c1'),
        child('c2', {
          mediaType: 'VIDEO',
          mediaUrl: 'https://cdn.example/c2.mp4',
          thumbnailUrl: 'https://cdn.example/c2_thumb.jpg',
        }),
        child('c3', { mediaUrl: '' }),
      ],
    })
    expect(view).toEqual({
      kind: 'slider',
      images: [
        { key: 'c1', imageUrl: 'https://cdn.example/c1.jpg', showVideoLabel: false },
        { key: 'c2', imageUrl: 'https://cdn.example/c2_thumb.jpg', showVideoLabel: true },
        { key: 'c3', imageUrl: '', showVideoLabel: false },
      ],
    })
  })

  // テストケース: 子メディアが 1 件だけで、それが動画のカルーセル
  // 期待値: サムネイルを表示し、「動画」ラベルを付ける
  it('labels a single video child', () => {
    const video = child('c1', { mediaType: 'VIDEO', thumbnailUrl: 'https://cdn.example/t.jpg' })
    expect(postMediaView({ ...base, children: [video] })).toEqual({
      kind: 'single',
      image: { key: 'c1', imageUrl: 'https://cdn.example/t.jpg', showVideoLabel: true },
      badge: '複数枚',
    })
  })
})

describe('sliderPositionLabel', () => {
  // テストケース: 5 件中の先頭と 2 枚目
  // 期待値: 「現在位置 / 件数」を 1 始まりで返す
  it('formats the current position', () => {
    expect(sliderPositionLabel(0, 5)).toBe('1 / 5')
    expect(sliderPositionLabel(1, 5)).toBe('2 / 5')
  })
})

describe('sliderIndexAt', () => {
  // テストケース: 幅 300 のスライダーを、途中・端・端を越えた位置までスクロールする
  // 期待値: 最も近い子メディアの位置を返し、0 から件数 - 1 の範囲に収める
  it('rounds the scroll position to the nearest image', () => {
    expect(sliderIndexAt(0, 300, 3)).toBe(0)
    expect(sliderIndexAt(140, 300, 3)).toBe(0)
    expect(sliderIndexAt(160, 300, 3)).toBe(1)
    expect(sliderIndexAt(600, 300, 3)).toBe(2)
    expect(sliderIndexAt(900, 300, 3)).toBe(2)
    expect(sliderIndexAt(-20, 300, 3)).toBe(0)
    expect(sliderIndexAt(100, 0, 3)).toBe(0)
  })
})
