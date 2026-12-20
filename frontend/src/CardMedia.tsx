import { useRef, useState } from 'react'
import type { Ref } from 'react'
import { postMediaView, sliderIndexAt, sliderPositionLabel } from './postMedia'
import type { CardImage } from './postMedia'
import type { PostContent } from './postsDto'

const LABEL_CLASS = 'absolute rounded-full bg-black/60 px-2 py-0.5 text-xs text-white'
const BADGE_CLASS = `${LABEL_CLASS} top-2 right-2`

/** カードの画像部分。カルーセルの子メディアが 2 件以上あればスライダーにする。 */
export default function CardMedia({ post }: { post: PostContent }) {
  const view = postMediaView(post)
  if (view.kind === 'slider') {
    return <MediaSlider images={view.images} />
  }
  return (
    <>
      <CardImageView image={view.image} />
      {view.badge && <span className={BADGE_CLASS}>{view.badge}</span>}
    </>
  )
}

function MediaSlider({ images }: { images: CardImage[] }) {
  const trackRef = useRef<HTMLDivElement>(null)
  const prevRef = useRef<HTMLButtonElement>(null)
  const nextRef = useRef<HTMLButtonElement>(null)
  const [index, setIndex] = useState(0)
  const last = images.length - 1

  function scrollToIndex(next: number) {
    const track = trackRef.current
    if (!track) {
      return
    }
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    track.scrollTo({ left: next * track.clientWidth, behavior: reduceMotion ? 'auto' : 'smooth' })
    // 端に着くと押したボタンが無効になりフォーカスが外れるため、反対側のボタンへ移す。
    if (next === 0) {
      nextRef.current?.focus()
    } else if (next === last) {
      prevRef.current?.focus()
    }
  }

  return (
    <>
      <div
        ref={trackRef}
        onScroll={(event) => {
          const track = event.currentTarget
          const next = sliderIndexAt(track.scrollLeft, track.clientWidth, images.length)
          if (next !== index) {
            // 見えなくなった子メディアの動画を鳴らし続けないよう、切り替えたら止める。
            track.querySelectorAll('video').forEach((video) => {
              video.pause()
            })
            setIndex(next)
          }
        }}
        className="flex size-full snap-x snap-mandatory overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {images.map((image, imageIndex) => (
          <div
            key={`${imageIndex}-${image.key}`}
            className="relative size-full shrink-0 snap-start"
          >
            <CardImageView image={image} />
          </div>
        ))}
      </div>
      <span className={BADGE_CLASS}>{sliderPositionLabel(index, images.length)}</span>
      {/* 細かいポインタの端末（PC）では、続きがあることに気づけるようボタンを常に表示する。 */}
      <SliderButton
        ref={prevRef}
        direction="prev"
        disabled={index === 0}
        onClick={() => scrollToIndex(index - 1)}
      />
      <SliderButton
        ref={nextRef}
        direction="next"
        disabled={index === last}
        onClick={() => scrollToIndex(index + 1)}
      />
    </>
  )
}

function SliderButton({
  ref,
  direction,
  disabled,
  onClick,
}: {
  ref: Ref<HTMLButtonElement>
  direction: 'prev' | 'next'
  disabled: boolean
  onClick: () => void
}) {
  const isPrev = direction === 'prev'
  return (
    <button
      ref={ref}
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={isPrev ? '前の画像' : '次の画像'}
      className={`absolute top-1/2 hidden size-8 -translate-y-1/2 place-items-center rounded-full bg-white/85 text-lg leading-none text-on-photo-control shadow pointer-fine:grid hover:bg-white focus-visible:outline-2 focus-visible:outline-on-photo-focus disabled:cursor-default disabled:opacity-30 ${isPrev ? 'left-2' : 'right-2'}`}
    >
      <span aria-hidden="true">{isPrev ? '‹' : '›'}</span>
    </button>
  )
}

/** いま再生中の動画。別の動画を再生したら止めて、同時に鳴るのを 1 本にする。 */
let playingVideo: HTMLVideoElement | null = null

/**
 * タップで動画に切り替わった直後に再生を始める。失敗しても操作部品から再生し直せる。
 * 再描画のたびに呼ばれて一時停止中の動画が動き出さないよう、ref には同じ関数を渡す。
 */
function startPlaying(video: HTMLVideoElement | null) {
  video?.play().catch(() => undefined)
}

/** idle: サムネイルと再生ボタン、playing: 動画、error: 再生できなかった（サムネイルに戻す）。 */
type VideoState = 'idle' | 'playing' | 'error'

function CardImageView({ image }: { image: CardImage }) {
  const [failed, setFailed] = useState(false)
  const [videoState, setVideoState] = useState<VideoState>('idle')

  if (image.videoUrl && videoState === 'playing') {
    return (
      <video
        ref={startPlaying}
        src={image.videoUrl}
        controls
        playsInline
        preload="metadata"
        onPlay={(event) => {
          const video = event.currentTarget
          if (playingVideo && playingVideo !== video) {
            playingVideo.pause()
          }
          playingVideo = video
        }}
        onError={() => setVideoState('error')}
        className="size-full bg-black object-contain"
      />
    )
  }

  return (
    <>
      {image.imageUrl && !failed ? (
        <img
          src={image.imageUrl}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
          className="size-full object-cover"
        />
      ) : (
        <div className="grid size-full place-items-center text-4xl" aria-hidden="true">
          🍽️
        </div>
      )}
      {image.videoUrl && videoState === 'idle' && (
        <button
          type="button"
          onClick={() => setVideoState('playing')}
          aria-label="動画を再生"
          className="group absolute inset-0 grid place-items-center focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-on-photo-focus"
        >
          <span
            aria-hidden="true"
            className="grid size-14 place-items-center rounded-full bg-black/55 pl-1 text-2xl text-white shadow group-hover:bg-black/70"
          >
            ▶
          </span>
        </button>
      )}
      {videoState === 'error' ? (
        <span className={`${LABEL_CLASS} bottom-2 left-2`}>再生できませんでした</span>
      ) : (
        image.showVideoLabel && <span className={`${LABEL_CLASS} bottom-2 left-2`}>動画</span>
      )}
    </>
  )
}
