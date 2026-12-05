import { asArray, asRecord, readNullableString, readNumber, readString } from './dtoGuards'

export type Post = {
  id: number
  accountId: number
  username: string
  mediaId: string
  caption: string
  permalink: string
  mediaType: string
  mediaUrl: string
  thumbnailUrl: string
  postedAt: string
}

export type PostsPage = {
  posts: Post[]
  /** 続きを読み込むためのカーソル。続きがなければ null。 */
  nextCursor: string | null
}

function parsePost(item: unknown): Post {
  const post = asRecord(item, 'post')
  return {
    id: readNumber(post, 'id'),
    accountId: readNumber(post, 'accountId'),
    username: readString(post, 'username'),
    mediaId: readString(post, 'mediaId'),
    caption: readString(post, 'caption'),
    permalink: readString(post, 'permalink'),
    mediaType: readString(post, 'mediaType'),
    mediaUrl: readString(post, 'mediaUrl'),
    thumbnailUrl: readString(post, 'thumbnailUrl'),
    postedAt: readString(post, 'postedAt'),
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
