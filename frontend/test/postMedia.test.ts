import {
  cardAspectRatio,
  DEFAULT_CARD_ASPECT_RATIO,
  postMediaView,
  sliderIndexAt,
  sliderPositionLabel,
} from '../src/postMedia'
import type { ChildMedia, PostContent } from '../src/postsDto'

const base: PostContent = {
  username: 'a',
  mediaId: 'm',
  caption: '',
  permalink: '',
  mediaType: 'CAROUSEL_ALBUM',
  mediaUrl: 'https://cdn.example/cover.jpg',
  thumbnailUrl: '',
  videoUrl: '',
  postedAt: '2026-12-05T00:00:00Z',
  children: [],
  extraction: { status: 'pending', places: [] },
}

function child(mediaId: string, overrides: Partial<ChildMedia> = {}): ChildMedia {
  return {
    mediaId,
    mediaType: 'IMAGE',
    mediaUrl: `https://cdn.example/${mediaId}.jpg`,
    thumbnailUrl: '',
    videoUrl: '',
    ...overrides,
  }
}

describe('postMediaView', () => {
  // テストケース: 子メディアのないカルーセル・画像・動画の投稿
  // 期待値: 親の画像を 1 枚で表示し、右上のラベルは今までどおり（カルーセルは「複数枚」、動画は「動画」）。
  //         動画は親の videoUrl（中継 API のパス）を再生用の URL にする
  it('shows the post itself when there are no children', () => {
    expect(postMediaView(base)).toEqual({
      kind: 'single',
      image: {
        key: 'm',
        imageUrl: 'https://cdn.example/cover.jpg',
        videoUrl: '',
        showVideoLabel: false,
      },
      badge: '複数枚',
    })
    expect(postMediaView({ ...base, mediaType: 'IMAGE' })).toEqual({
      kind: 'single',
      image: {
        key: 'm',
        imageUrl: 'https://cdn.example/cover.jpg',
        videoUrl: '',
        showVideoLabel: false,
      },
      badge: null,
    })
    expect(
      postMediaView({
        ...base,
        mediaType: 'VIDEO',
        mediaUrl: 'https://cdn.example/v.mp4',
        thumbnailUrl: 'https://cdn.example/v.jpg',
        videoUrl: '/api/posts/1/videos/m',
      }),
    ).toEqual({
      kind: 'single',
      image: {
        key: 'm',
        imageUrl: 'https://cdn.example/v.jpg',
        videoUrl: '/api/posts/1/videos/m',
        showVideoLabel: false,
      },
      badge: '動画',
    })
  })

  // テストケース: media_url が返らず、中継できない動画の投稿（ダウンロード設定や著作権チェック）
  // 期待値: サムネイルだけを表示し、再生用の URL は空文字になる
  it('leaves videoUrl empty when the video has no media url', () => {
    expect(
      postMediaView({
        ...base,
        mediaType: 'VIDEO',
        mediaUrl: '',
        thumbnailUrl: 'https://cdn.example/v.jpg',
      }),
    ).toEqual({
      kind: 'single',
      image: {
        key: 'm',
        imageUrl: 'https://cdn.example/v.jpg',
        videoUrl: '',
        showVideoLabel: false,
      },
      badge: '動画',
    })
  })

  // テストケース: 子メディアが 1 件だけのカルーセル
  // 期待値: その子メディアを 1 枚の画像として表示し、右上は「複数枚」のまま
  it('shows a single child as a plain image', () => {
    expect(postMediaView({ ...base, children: [child('c1')] })).toEqual({
      kind: 'single',
      image: {
        key: 'c1',
        imageUrl: 'https://cdn.example/c1.jpg',
        videoUrl: '',
        showVideoLabel: false,
      },
      badge: '複数枚',
    })
  })

  // テストケース: 画像・動画・URL が空の子メディアを持つカルーセル
  // 期待値: 親の画像を使わず子メディアだけでスライダーを作り、動画はサムネイルと「動画」ラベル、
  //         URL が空の子メディアは空文字（プレースホルダー）になる。再生用の URL は動画の子メディアだけに入る
  it('builds images from children only', () => {
    const view = postMediaView({
      ...base,
      children: [
        child('c1'),
        child('c2', {
          mediaType: 'VIDEO',
          mediaUrl: 'https://cdn.example/c2.mp4',
          thumbnailUrl: 'https://cdn.example/c2_thumb.jpg',
          videoUrl: '/api/posts/1/videos/c2',
        }),
        child('c3', { mediaUrl: '' }),
      ],
    })
    expect(view).toEqual({
      kind: 'slider',
      images: [
        { key: 'c1', imageUrl: 'https://cdn.example/c1.jpg', videoUrl: '', showVideoLabel: false },
        {
          key: 'c2',
          imageUrl: 'https://cdn.example/c2_thumb.jpg',
          videoUrl: '/api/posts/1/videos/c2',
          showVideoLabel: true,
        },
        { key: 'c3', imageUrl: '', videoUrl: '', showVideoLabel: false },
      ],
    })
  })

  // テストケース: 子メディアが 1 件だけで、それが動画のカルーセル
  // 期待値: サムネイルを表示し、「動画」ラベルと再生用の URL を付ける
  it('labels a single video child', () => {
    const video = child('c1', {
      mediaType: 'VIDEO',
      mediaUrl: 'https://cdn.example/c1.mp4',
      thumbnailUrl: 'https://cdn.example/t.jpg',
      videoUrl: '/api/posts/1/videos/c1',
    })
    expect(postMediaView({ ...base, children: [video] })).toEqual({
      kind: 'single',
      image: {
        key: 'c1',
        imageUrl: 'https://cdn.example/t.jpg',
        videoUrl: '/api/posts/1/videos/c1',
        showVideoLabel: true,
      },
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

describe('cardAspectRatio', () => {
  // テストケース: 正方形、4:5、3:4、横長 1.91:1 の画像
  // 期待値: 画像の比率をそのまま返す
  it('uses the image ratio within the allowed range', () => {
    expect(cardAspectRatio(1080, 1080)).toBe(1)
    expect(cardAspectRatio(1080, 1350)).toBe(0.8)
    expect(cardAspectRatio(1080, 1440)).toBe(0.75)
    expect(cardAspectRatio(1910, 1000)).toBe(1.91)
  })

  // テストケース: リールのサムネイル（9:16）と、範囲より横長の画像
  // 期待値: 3:4 から 1.91:1 の範囲に収める
  it('clamps extreme ratios', () => {
    expect(cardAspectRatio(1080, 1920)).toBe(0.75)
    expect(cardAspectRatio(3000, 1000)).toBe(1.91)
  })

  // テストケース: 大きさが 0（読み込めていない画像）
  // 期待値: 既定の正方形にする
  it('falls back to a square when the size is unknown', () => {
    expect(cardAspectRatio(0, 0)).toBe(DEFAULT_CARD_ASPECT_RATIO)
    expect(cardAspectRatio(1080, 0)).toBe(DEFAULT_CARD_ASPECT_RATIO)
  })
})
