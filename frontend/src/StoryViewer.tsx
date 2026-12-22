import { useEffect, useRef, useState } from 'react'
import type { Ref } from 'react'
import Avatar from './Avatar'
import { formatRelativeTime } from './formatters'
import { previewImageUrl } from './postsDto'
import { currentStory, nextStory, previousStory } from './stories'
import type { StoryPlayback } from './stories'
import type { Story } from './storiesDto'

type Props = {
  playback: StoryPlayback
  onMove: (playback: StoryPlayback) => void
  onClose: () => void
  onSeen: (story: Story) => void
}

// 写真と動画の上なので、表示テーマで色を変えない。
const CONTROL_CLASS =
  'grid size-10 shrink-0 place-items-center rounded-full bg-white/15 text-lg hover:bg-white/30 focus-visible:outline-2 focus-visible:outline-white'

/** ストーリーを 1 件ずつ、画面いっぱいに見せるダイアログ。自動では次へ送らない。 */
export default function StoryViewer({ playback, onMove, onClose, onSeen }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const nextRef = useRef<HTMLButtonElement>(null)
  // 夜に急に鳴らないように、開くたびに音を消して始める。オンにしたら、閉じるまで次の動画にも引き継ぐ。
  const [muted, setMuted] = useState(true)
  const { account, story } = currentStory(playback)

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) {
      dialog.showModal()
      nextRef.current?.focus()
    }
    // 後ろの一覧がスクロールして、閉じたときに位置が変わらないようにする。
    const root = document.documentElement
    const previousOverflow = root.style.overflow
    root.style.overflow = 'hidden'
    return () => {
      root.style.overflow = previousOverflow
    }
  }, [])

  useEffect(() => {
    onSeen(story)
  }, [story, onSeen])

  const goNext = () => {
    const next = nextStory(playback)
    if (next === null) {
      onClose()
    } else {
      onMove(next)
    }
  }
  const goPrevious = () => onMove(previousStory(playback))

  // 音や再生のボタンは画像に移ると消え、フォーカスがダイアログの外へ出る。それでも矢印キーが効くように、
  // ダイアログではなく window で受ける。
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
        return
      }
      if (event.key === 'ArrowRight') {
        event.preventDefault()
        goNext()
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault()
        goPrevious()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  })

  return (
    <dialog
      ref={dialogRef}
      aria-label={`@${account.username} のストーリー`}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="m-0 h-dvh max-h-none w-full max-w-none flex-col bg-black p-0 pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] text-white open:flex"
    >
      <div className="mx-auto flex w-full max-w-xl shrink-0 items-center gap-3 px-3 py-2">
        <Avatar username={account.username} profilePictureUrl={account.profilePictureUrl} />
        <div aria-live="polite" className="min-w-0 flex-1">
          <p className="truncate text-sm font-bold">@{account.username}</p>
          <p className="text-xs text-white/75">
            <span className="sr-only">{account.stories.length}件中 </span>
            {playback.storyIndex + 1}
            <span aria-hidden="true"> / {account.stories.length}</span>
            <span className="sr-only">件目</span>
            <span className="ml-2">{formatRelativeTime(story.postedAt)}</span>
          </p>
        </div>
        {story.videoUrl && (
          <button
            type="button"
            onClick={() => setMuted(!muted)}
            aria-label={muted ? '音を出す' : '音を消す'}
            className={CONTROL_CLASS}
          >
            <SpeakerIcon muted={muted} />
          </button>
        )}
        <button type="button" onClick={onClose} aria-label="閉じる" className={CONTROL_CLASS}>
          <span aria-hidden="true">✕</span>
        </button>
      </div>

      <div className="relative min-h-0 flex-1">
        {/* 開けなかったことや再生の状態を次の 1 件に持ち越さないように、ストーリーごとに作り直す。 */}
        <StoryMedia
          key={`${account.accountId}-${story.mediaId}`}
          story={story}
          username={account.username}
          muted={muted}
        />
        <TapZone side="left" label="前のストーリー" onClick={goPrevious} />
        <TapZone side="right" label="次のストーリー" onClick={goNext} ref={nextRef} />
      </div>

      <div className="mx-auto w-full max-w-xl shrink-0 space-y-2 px-3 py-2 text-sm">
        {story.caption && (
          <p className="max-h-[20dvh] overflow-y-auto overscroll-contain wrap-anywhere whitespace-pre-wrap">
            {story.caption}
          </p>
        )}
        {story.permalink && (
          <a
            href={story.permalink}
            target="_blank"
            rel="noreferrer"
            className="inline-block rounded py-1 text-white/85 underline hover:text-white focus-visible:outline-2 focus-visible:outline-white"
          >
            Instagram で開く
          </a>
        )}
      </div>
    </dialog>
  )
}

/** 音のアイコン。絵文字は黒い背景で見分けにくいので、文字と同じ色の線で描く。 */
function SpeakerIcon({ muted }: { muted: boolean }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="size-5"
    >
      <path d="M11 5 6 9H3v6h3l5 4z" fill="currentColor" />
      <path d={muted ? 'm16 9 6 6m0-6-6 6' : 'M15.5 8.5a5 5 0 0 1 0 7m3-10a9 9 0 0 1 0 13'} />
    </svg>
  )
}

/** 画面の左右の半分。タップで前後に送る。矢印は PC（細かいポインタの端末）だけに見せる。 */
function TapZone({
  side,
  label,
  onClick,
  ref,
}: {
  side: 'left' | 'right'
  label: string
  onClick: () => void
  ref?: Ref<HTMLButtonElement>
}) {
  return (
    <button
      ref={ref}
      type="button"
      onClick={onClick}
      aria-label={label}
      className={`absolute inset-y-0 flex w-1/2 touch-manipulation items-center px-3 select-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-white ${
        side === 'left' ? 'left-0 justify-start' : 'right-0 justify-end'
      }`}
    >
      <span
        aria-hidden="true"
        className="hidden size-10 place-items-center rounded-full bg-white/85 text-2xl leading-none text-on-photo-control shadow pointer-fine:grid"
      >
        {side === 'left' ? '‹' : '›'}
      </span>
    </button>
  )
}

function StoryMedia({
  story,
  username,
  muted,
}: {
  story: Story
  username: string
  muted: boolean
}) {
  const [failed, setFailed] = useState(false)
  const isVideo = story.mediaType === 'VIDEO'
  const url = isVideo ? story.videoUrl : previewImageUrl(story)

  if (!url || failed) {
    return (
      <p role="status" className="grid size-full place-items-center text-white/85">
        表示できません
      </p>
    )
  }
  if (isVideo) {
    return <StoryVideo story={story} muted={muted} onError={() => setFailed(true)} />
  }
  return (
    <img
      src={url}
      alt={`@${username} のストーリーの画像`}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="size-full object-contain"
    />
  )
}

function StoryVideo({
  story,
  muted,
  onError,
}: {
  story: Story
  muted: boolean
  onError: () => void
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  // 自動再生を止められたとき、最後まで再生したとき、端末の都合で止まったときに、再生ボタンを出す。
  const [stopped, setStopped] = useState(false)

  const play = () => {
    videoRef.current?.play().catch((error: unknown) => {
      // すぐ次へ送って中断したとき（AbortError）などは、止められたのではないので出さない。
      if (error instanceof DOMException && error.name === 'NotAllowedError') {
        setStopped(true)
      }
    })
  }

  useEffect(play, [])

  return (
    <>
      <video
        ref={videoRef}
        src={story.videoUrl}
        poster={story.thumbnailUrl || undefined}
        muted={muted}
        playsInline
        preload="auto"
        onPlay={() => setStopped(false)}
        onPause={() => setStopped(true)}
        onError={onError}
        className="size-full object-contain"
      />
      {stopped && (
        <button
          type="button"
          onClick={play}
          aria-label="動画を再生"
          className="absolute top-1/2 left-1/2 z-10 grid size-16 -translate-1/2 place-items-center rounded-full bg-black/55 pl-1 text-2xl text-white shadow hover:bg-black/70 focus-visible:outline-2 focus-visible:outline-white"
        >
          <span aria-hidden="true">▶</span>
        </button>
      )}
    </>
  )
}
