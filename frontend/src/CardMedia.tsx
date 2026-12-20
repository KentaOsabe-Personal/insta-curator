import { useRef, useState } from 'react'
import type { Ref } from 'react'
import {
  cardAspectRatio,
  DEFAULT_CARD_ASPECT_RATIO,
  postMediaView,
  sliderIndexAt,
  sliderPositionLabel,
} from './postMedia'
import type { CardImage } from './postMedia'
import type { PostContent } from './postsDto'

const LABEL_CLASS = 'absolute rounded-full bg-black/60 px-2 py-0.5 text-xs text-white'
const BADGE_CLASS = `${LABEL_CLASS} top-2 right-2`

/** 読み込んだ画像の大きさを渡す。枠の比率を画像に合わせるのに使う。 */
type ImageLoadHandler = (image: HTMLImageElement) => void

/**
 * カードの画像部分。カルーセルの子メディアが 2 件以上あればスライダーにする。
 * 枠の比率は（スライダーでは 1 枚目の）画像に合わせ、読み込むまでは正方形にしておく。
 * Instagram はカルーセルの子メディアを 1 枚目の比率にそろえるため、1 枚目だけを見る。
 */
export default function CardMedia({ post }: { post: PostContent }) {
  const view = postMediaView(post)
  const firstImageUrl =
    view.kind === 'slider' ? (view.images[0]?.imageUrl ?? '') : view.image.imageUrl
  // 別の投稿に差し替わったときに前の画像の比率を使わないよう、測った画像の URL も持つ。
  const [measured, setMeasured] = useState<{ imageUrl: string; ratio: number } | null>(null)
  const ratio = measured?.imageUrl === firstImageUrl ? measured.ratio : DEFAULT_CARD_ASPECT_RATIO

  function handleFirstImageLoad(image: HTMLImageElement) {
    setMeasured({
      imageUrl: firstImageUrl,
      ratio: cardAspectRatio(image.naturalWidth, image.naturalHeight),
    })
  }

  return (
    <div className="relative w-full" style={{ aspectRatio: ratio }}>
      {view.kind === 'slider' ? (
        <MediaSlider images={view.images} onFirstImageLoad={handleFirstImageLoad} />
      ) : (
        <>
          <CardImageView image={view.image} onImageLoad={handleFirstImageLoad} />
          {view.badge && <span className={BADGE_CLASS}>{view.badge}</span>}
        </>
      )}
    </div>
  )
}

function MediaSlider({
  images,
  onFirstImageLoad,
}: {
  images: CardImage[]
  onFirstImageLoad: ImageLoadHandler
}) {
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
            <CardImageView
              image={image}
              onImageLoad={imageIndex === 0 ? onFirstImageLoad : undefined}
            />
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

function CardImageView({
  image,
  onImageLoad,
}: {
  image: CardImage
  onImageLoad?: ImageLoadHandler
}) {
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
          onLoad={(event) => onImageLoad?.(event.currentTarget)}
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
