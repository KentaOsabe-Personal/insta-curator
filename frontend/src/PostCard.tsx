import { useState } from 'react'
import { formatRelativeTime } from './formatters'
import CardMedia from './CardMedia'
import CardPlaces from './CardPlaces'
import { splitHashtags } from './postsDto'
import type { Post } from './postsDto'
import SaveButton from './SaveButton'

type Props = {
  post: Post
  isNew: boolean
  onSelectAccount: () => void
  onSearchHashtag: (hashtag: string) => void
  onSave: () => Promise<void>
  onUnsave: () => Promise<void>
}

export default function PostCard({
  post,
  isNew,
  onSelectAccount,
  onSearchHashtag,
  onSave,
  onUnsave,
}: Props) {
  const [expanded, setExpanded] = useState(false)
  const longCaption = post.caption.length > 120

  return (
    <article className="flex h-full flex-col overflow-hidden rounded-xl border border-line bg-panel">
      <div className="relative aspect-square bg-accent-soft">
        <CardMedia post={post} />
        {isNew && (
          <span className="absolute top-2 left-2 rounded-full bg-accent px-2 py-0.5 text-xs font-bold text-on-fill">
            NEW
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-2 gap-y-2 text-sm">
          <button
            type="button"
            onClick={onSelectAccount}
            className="justify-self-start truncate font-semibold hover:underline"
          >
            @{post.username}
          </button>
          <time dateTime={post.postedAt} className="text-xs text-muted">
            {formatRelativeTime(post.postedAt)}
          </time>
          <SaveButton saved={post.saved} onSave={onSave} onUnsave={onUnsave} />
        </div>

        {post.caption ? (
          <p
            className={`text-sm wrap-anywhere whitespace-pre-wrap ${expanded ? '' : 'line-clamp-4'}`}
          >
            {splitHashtags(post.caption).map((part, index) =>
              part.hashtag ? (
                <button
                  key={index}
                  type="button"
                  onClick={() => onSearchHashtag(part.text)}
                  title={`${part.text} で検索`}
                  className="text-accent hover:underline"
                >
                  {part.text}
                </button>
              ) : (
                <span key={index}>{part.text}</span>
              ),
            )}
          </p>
        ) : (
          <p className="text-sm text-muted">（キャプションなし）</p>
        )}

        <CardPlaces extraction={post.extraction} />

        <div className="mt-auto flex items-center justify-between pt-1 text-xs">
          {longCaption ? (
            <button
              type="button"
              onClick={() => setExpanded((value) => !value)}
              aria-expanded={expanded}
              className="text-muted hover:underline"
            >
              {expanded ? '閉じる' : '続きを読む'}
            </button>
          ) : (
            <span />
          )}
          {post.permalink && (
            <a
              href={post.permalink}
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-accent hover:underline"
            >
              Instagram で見る ↗
            </a>
          )}
        </div>
      </div>
    </article>
  )
}
