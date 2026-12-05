import { previewImageUrl } from './postsDto'
import type { Post } from './postsDto'

/** カードの画像の 1 枚分。imageUrl が空文字のときはプレースホルダーを表示する。 */
export type Slide = {
  key: string
  imageUrl: string
  /** 子メディアが動画のときに付ける「動画」ラベル。 */
  videoLabel: boolean
}

/**
 * カードの画像の表示のしかた。
 * - single: 1 枚の画像。badge は右上のラベル（なければ null）。
 * - slider: 子メディアだけで作るスライダー。右上には現在位置を表示する。
 */
export type PostMediaView =
  { kind: 'single'; slide: Slide; badge: string | null } | { kind: 'slider'; slides: Slide[] }

const MEDIA_TYPE_LABEL: Record<string, string> = {
  CAROUSEL_ALBUM: '複数枚',
  VIDEO: '動画',
}

export function postMediaView(post: Post): PostMediaView {
  const badge = MEDIA_TYPE_LABEL[post.mediaType] ?? null
  const childSlides = post.children.map((child): Slide => ({
    key: child.mediaId,
    imageUrl: previewImageUrl(child),
    videoLabel: child.mediaType === 'VIDEO',
  }))
  if (childSlides.length >= 2) {
    // 親の画像は 1 枚目の子メディアと重なるため使わない。
    return { kind: 'slider', slides: childSlides }
  }
  if (childSlides.length === 1) {
    // 切り替えられない操作部品は見せず、カルーセルであることは「複数枚」で伝える。
    return { kind: 'single', slide: childSlides[0], badge }
  }
  // 子メディアがない投稿（カルーセル以外や、子メディアが取れていない投稿）は今までどおり。
  return {
    kind: 'single',
    slide: { key: post.mediaId, imageUrl: previewImageUrl(post), videoLabel: false },
    badge,
  }
}

/** スライダーの右上に出す「現在位置 / 件数」。index は 0 始まり。 */
export function slidePositionLabel(index: number, count: number): string {
  return `${index + 1} / ${count}`
}

/** 横スクロールの位置から、いちばん近い子メディアの位置（0 始まり）を求める。 */
export function slideIndexAt(scrollLeft: number, slideWidth: number, count: number): number {
  if (slideWidth <= 0 || count <= 0) {
    return 0
  }
  return Math.min(Math.max(Math.round(scrollLeft / slideWidth), 0), count - 1)
}
