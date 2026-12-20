import { previewImageUrl } from './postsDto'
import type { PostContent } from './postsDto'

/**
 * カードに表示する 1 枚分の画像（子メディア、または子メディアがない投稿そのもの）。
 * imageUrl が空文字のときはプレースホルダーを表示する。
 */
export type CardImage = {
  key: string
  imageUrl: string
  /** タップで再生する動画の URL。動画でないときや、動画の URL が取れていないときは空文字。 */
  videoUrl: string
  /** 子メディアが動画のときに付ける「動画」ラベル。投稿そのものの動画は右上のラベルで示す。 */
  showVideoLabel: boolean
}

/**
 * カードの画像の表示のしかた。
 * - single: 1 枚の画像。badge は右上のラベル（なければ null）。
 * - slider: 子メディアだけで作るスライダー。右上には現在位置を表示する。
 */
export type PostMediaView =
  | { kind: 'single'; image: CardImage; badge: string | null }
  | { kind: 'slider'; images: CardImage[] }

const MEDIA_TYPE_LABEL: Record<string, string> = {
  CAROUSEL_ALBUM: '複数枚',
  VIDEO: '動画',
}

export function postMediaView(post: PostContent): PostMediaView {
  const badge = MEDIA_TYPE_LABEL[post.mediaType] ?? null
  const childImages = post.children.map((child): CardImage => ({
    key: child.mediaId,
    imageUrl: previewImageUrl(child),
    videoUrl: child.videoUrl,
    showVideoLabel: child.mediaType === 'VIDEO',
  }))
  if (childImages.length >= 2) {
    // 親の画像は 1 枚目の子メディアと重なるため使わない。
    return { kind: 'slider', images: childImages }
  }
  const [onlyChild] = childImages
  if (onlyChild) {
    // 切り替えられない操作部品は見せず、カルーセルであることは「複数枚」で伝える。
    return { kind: 'single', image: onlyChild, badge }
  }
  // 子メディアがない投稿（カルーセル以外や、子メディアが取れていない投稿）は今までどおり。
  return {
    kind: 'single',
    image: {
      key: post.mediaId,
      imageUrl: previewImageUrl(post),
      videoUrl: post.videoUrl,
      showVideoLabel: false,
    },
    badge,
  }
}

/** スライダーの右上に出す「現在位置 / 件数」。index は 0 始まり。 */
export function sliderPositionLabel(index: number, count: number): string {
  return `${index + 1} / ${count}`
}

/** 横スクロールの位置から、いちばん近い子メディアの位置（0 始まり）を求める。 */
export function sliderIndexAt(scrollLeft: number, imageWidth: number, count: number): number {
  if (imageWidth <= 0 || count <= 0) {
    return 0
  }
  return Math.min(Math.max(Math.round(scrollLeft / imageWidth), 0), count - 1)
}

/** 画像の比率がわかるまで（または読み込めなかったとき）の枠の比率（幅 / 高さ）。 */
export const DEFAULT_CARD_ASPECT_RATIO = 1

/**
 * 枠の比率の範囲（幅 / 高さ）。Instagram に載せられる縦長の上限の 3:4 から、横長の上限の 1.91:1 まで。
 * リールのサムネイル（9:16）などはこの範囲に収め、はみ出す分は object-cover で切る。
 */
const MIN_CARD_ASPECT_RATIO = 3 / 4
const MAX_CARD_ASPECT_RATIO = 1.91

/** 読み込んだ画像の大きさから、カードの画像の枠の比率（幅 / 高さ）を求める。 */
export function cardAspectRatio(width: number, height: number): number {
  if (width <= 0 || height <= 0) {
    return DEFAULT_CARD_ASPECT_RATIO
  }
  return Math.min(Math.max(width / height, MIN_CARD_ASPECT_RATIO), MAX_CARD_ASPECT_RATIO)
}
