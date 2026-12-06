import {
  asArray,
  asRecord,
  readBoolean,
  readNullableString,
  readNumber,
  readString,
} from './dtoGuards'
import { parseExtraction } from './extractionsDto'
import type { PlaceExtraction } from './extractionsDto'

/** カルーセルに含まれる、1 枚ずつの画像または動画。URL がないときは空文字。 */
export type ChildMedia = {
  mediaId: string
  mediaType: string
  mediaUrl: string
  thumbnailUrl: string
  /** 動画を中継する API のパス。動画でない、または再生できないときは空文字。 */
  videoUrl: string
}

/** カードに表示する投稿の中身。投稿一覧の投稿と、保存した投稿で共通。 */
export type PostContent = {
  username: string
  mediaId: string
  caption: string
  permalink: string
  mediaType: string
  mediaUrl: string
  thumbnailUrl: string
  /** 動画を中継する API のパス。動画でない、または再生できないときは空文字。 */
  videoUrl: string
  postedAt: string
  /** カルーセルの子メディア。カルーセル以外や、子メディアが取れていない投稿では空。 */
  children: ChildMedia[]
  /** キャプションから抽出した場所。 */
  extraction: PlaceExtraction
}

/** 投稿一覧のカードに付ける保存の印。メモがあれば、★ で解除するときに確認する。 */
export type SavedMark = {
  id: number
  hasMemo: boolean
}

export type Post = PostContent & {
  id: number
  accountId: number
  /** 未保存なら null。 */
  saved: SavedMark | null
}

export type PostsPage = {
  posts: Post[]
  /** 続きを読み込むためのカーソル。続きがなければ null。 */
  nextCursor: string | null
}

function parseChild(item: unknown): ChildMedia {
  const child = asRecord(item, 'child media')
  return {
    mediaId: readString(child, 'mediaId'),
    mediaType: readString(child, 'mediaType'),
    mediaUrl: readString(child, 'mediaUrl'),
    thumbnailUrl: readString(child, 'thumbnailUrl'),
    videoUrl: readString(child, 'videoUrl'),
  }
}

function parseSavedMark(value: unknown): SavedMark | null {
  if (value === null) {
    return null
  }
  const mark = asRecord(value, 'saved')
  return { id: readNumber(mark, 'id'), hasMemo: readBoolean(mark, 'hasMemo') }
}

export function parsePostContent(item: unknown): PostContent {
  const post = asRecord(item, 'post')
  return {
    username: readString(post, 'username'),
    mediaId: readString(post, 'mediaId'),
    caption: readString(post, 'caption'),
    permalink: readString(post, 'permalink'),
    mediaType: readString(post, 'mediaType'),
    mediaUrl: readString(post, 'mediaUrl'),
    thumbnailUrl: readString(post, 'thumbnailUrl'),
    videoUrl: readString(post, 'videoUrl'),
    postedAt: readString(post, 'postedAt'),
    children: asArray(post.children, 'children').map(parseChild),
    extraction: parseExtraction(post.extraction),
  }
}

function parsePost(item: unknown): Post {
  const post = asRecord(item, 'post')
  return {
    ...parsePostContent(post),
    id: readNumber(post, 'id'),
    accountId: readNumber(post, 'accountId'),
    saved: parseSavedMark(post.saved),
  }
}

export function parsePostsPage(value: unknown): PostsPage {
  const record = asRecord(value, 'posts response')
  return {
    posts: asArray(record.posts, 'posts').map(parsePost),
    nextCursor: readNullableString(record, 'nextCursor'),
  }
}

export type CaptionPart = { text: string; hashtag: boolean }

const HASHTAG_PATTERN = /#[\p{L}\p{N}_]+/gu

/** キャプションをハッシュタグとそれ以外に分ける。つなげると元のキャプションに戻る。 */
export function splitHashtags(caption: string): CaptionPart[] {
  const parts: CaptionPart[] = []
  let last = 0
  for (const match of caption.matchAll(HASHTAG_PATTERN)) {
    if (match.index > last) {
      parts.push({ text: caption.slice(last, match.index), hashtag: false })
    }
    parts.push({ text: match[0], hashtag: true })
    last = match.index + match[0].length
  }
  if (last < caption.length) {
    parts.push({ text: caption.slice(last), hashtag: false })
  }
  return parts
}

/** 一覧に表示する画像。動画はサムネイルを優先し、取得できない場合は空文字。 */
export function previewImageUrl(
  post: Pick<Post, 'mediaType' | 'mediaUrl' | 'thumbnailUrl'>,
): string {
  if (post.mediaType === 'VIDEO') {
    return post.thumbnailUrl || ''
  }
  return post.mediaUrl || post.thumbnailUrl
}
