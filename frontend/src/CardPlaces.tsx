import type { PlaceExtraction } from './extractionsDto'
import { describePlace } from './formatters'

/**
 * カードに出す、キャプションから抽出した場所。
 * 未抽出・抽出中は「読み取り中」、場所 0 件は何も出さず、refusal は「読み取れませんでした」と出す。
 */
export default function CardPlaces({ extraction }: { extraction: PlaceExtraction }) {
  if (extraction.status === 'pending') {
    return <p className="text-xs text-muted">場所を読み取り中…</p>
  }
  if (extraction.status === 'refused') {
    return <p className="text-xs text-muted">場所を読み取れませんでした</p>
  }
  const places = extraction.places
    .map((place) => ({ label: describePlace(place), guessed: place.confidence === 'low' }))
    .filter((place) => place.label !== '')
  if (places.length === 0) {
    return null
  }
  return (
    <ul aria-label="場所" className="space-y-0.5 text-sm">
      {places.map((place, index) => (
        <li key={index} className="wrap-anywhere">
          <span aria-hidden="true">📍 </span>
          {place.label}
          {place.guessed && (
            <span
              title="ハッシュタグ・ユーザー名・文脈からの推測"
              className="ml-1.5 rounded-full border border-line px-1.5 text-xs text-muted"
            >
              推測
            </span>
          )}
        </li>
      ))}
    </ul>
  )
}
