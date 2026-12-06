import type { ExtractedPlace, PlaceExtraction } from './extractionsDto'
import { describePlace, mapsSearchUrl, placeLabelParts } from './formatters'

/**
 * カードに出す、キャプションから抽出した場所。
 * 未抽出・抽出中は「読み取り中」、場所 0 件は何も出さず、refusal は「読み取れませんでした」と出す。
 * 店名のある場所は「店名（エリア）」の部分を、Google マップの検索を別タブで開くリンクにする。
 */
export default function CardPlaces({ extraction }: { extraction: PlaceExtraction }) {
  if (extraction.status === 'pending') {
    return <p className="text-xs text-muted">場所を読み取り中…</p>
  }
  if (extraction.status === 'refused') {
    return <p className="text-xs text-muted">場所を読み取れませんでした</p>
  }
  const places = extraction.places
    .map((place) => ({ place, label: describePlace(place) }))
    .filter(({ label }) => label !== '')
  if (places.length === 0) {
    return null
  }
  return (
    <ul aria-label="場所" className="space-y-0.5 text-sm">
      {places.map(({ place, label }, index) => (
        <li key={index} className="wrap-anywhere">
          <span aria-hidden="true">📍 </span>
          <PlaceLabel place={place} label={label} />
        </li>
      ))}
    </ul>
  )
}

function PlaceLabel({ place, label }: { place: ExtractedPlace; label: string }) {
  const url = mapsSearchUrl(place)
  if (url === null) {
    return label
  }
  const { head, category } = placeLabelParts(place)
  return (
    <>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="underline decoration-muted underline-offset-2 hover:decoration-current"
      >
        {head}
      </a>
      {category && `・${category}`}
    </>
  )
}
