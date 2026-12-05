import { useRef, useState } from 'react'
import { postMediaView, slideIndexAt, slidePositionLabel } from './postMedia'
import type { Slide } from './postMedia'
import type { Post } from './postsDto'

const BADGE_CLASS = 'absolute top-2 right-2 rounded-full bg-black/60 px-2 py-0.5 text-xs text-white'

/** カードの画像部分。カルーセルの子メディアが 2 件以上あればスライダーにする。 */
export default function CardMedia({ post }: { post: Post }) {
  const view = postMediaView(post)
  if (view.kind === 'slider') {
    return <MediaSlider slides={view.slides} />
  }
  return (
    <>
      <SlideImage slide={view.slide} />
      {view.badge && <span className={BADGE_CLASS}>{view.badge}</span>}
    </>
  )
}

function MediaSlider({ slides }: { slides: Slide[] }) {
  const trackRef = useRef<HTMLDivElement>(null)
  const [index, setIndex] = useState(0)
  const last = slides.length - 1

  function scrollToSlide(next: number) {
    const track = trackRef.current
    if (!track) {
      return
    }
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    track.scrollTo({ left: next * track.clientWidth, behavior: reduceMotion ? 'auto' : 'smooth' })
  }

  return (
    <>
      <div
        ref={trackRef}
        onScroll={(event) => {
          const track = event.currentTarget
          setIndex(slideIndexAt(track.scrollLeft, track.clientWidth, slides.length))
        }}
        className="flex size-full snap-x snap-mandatory overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {slides.map((slide, slideIndex) => (
          <div
            key={`${slideIndex}-${slide.key}`}
            className="relative size-full shrink-0 snap-start"
          >
            <SlideImage slide={slide} />
          </div>
        ))}
      </div>
      <span className={BADGE_CLASS}>{slidePositionLabel(index, slides.length)}</span>
      {/* 細かいポインタの端末（PC）では、続きがあることに気づけるようボタンを常に表示する。 */}
      <SlideButton
        direction="prev"
        disabled={index === 0}
        onClick={() => scrollToSlide(index - 1)}
      />
      <SlideButton
        direction="next"
        disabled={index === last}
        onClick={() => scrollToSlide(index + 1)}
      />
    </>
  )
}

function SlideButton({
  direction,
  disabled,
  onClick,
}: {
  direction: 'prev' | 'next'
  disabled: boolean
  onClick: () => void
}) {
  const isPrev = direction === 'prev'
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={isPrev ? '前の画像' : '次の画像'}
      className={`absolute top-1/2 hidden size-8 -translate-y-1/2 place-items-center rounded-full bg-white/85 text-lg leading-none text-ink shadow pointer-fine:grid hover:bg-white focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-default disabled:opacity-30 ${isPrev ? 'left-2' : 'right-2'}`}
    >
      <span aria-hidden="true">{isPrev ? '‹' : '›'}</span>
    </button>
  )
}

function SlideImage({ slide }: { slide: Slide }) {
  const [failed, setFailed] = useState(false)
  return (
    <>
      {slide.imageUrl && !failed ? (
        <img
          src={slide.imageUrl}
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
      {slide.videoLabel && (
        <span className="absolute bottom-2 left-2 rounded-full bg-black/60 px-2 py-0.5 text-xs text-white">
          動画
        </span>
      )}
    </>
  )
}
