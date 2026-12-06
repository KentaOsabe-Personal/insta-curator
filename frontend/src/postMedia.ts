import { previewImageUrl } from './postsDto'
import type { ChildMedia, PostContent } from './postsDto'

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
    videoUrl: videoUrl(child),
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
      videoUrl: videoUrl(post),
      showVideoLabel: false,
    },
    badge,
  }
}

/** 動画の mediaUrl は動画ファイルそのものの URL。動画以外では空文字にする。 */
function videoUrl(media: Pick<ChildMedia, 'mediaType' | 'mediaUrl'>): string {
  return media.mediaType === 'VIDEO' ? media.mediaUrl : ''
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
