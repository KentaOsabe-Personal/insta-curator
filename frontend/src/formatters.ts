import type { ExtractedPlace } from './extractionsDto'

const MINUTE = 60 * 1000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

export function formatRelativeTime(iso: string, now: Date = new Date()): string {
  const time = new Date(iso)
  if (Number.isNaN(time.getTime())) {
    return ''
  }
  const diff = now.getTime() - time.getTime()
  if (diff < MINUTE) {
    return 'たった今'
  }
  if (diff < HOUR) {
    return `${Math.floor(diff / MINUTE)}分前`
  }
  if (diff < DAY) {
    return `${Math.floor(diff / HOUR)}時間前`
  }
  if (diff < 7 * DAY) {
    return `${Math.floor(diff / DAY)}日前`
  }
  return formatDate(time)
}

export function formatDate(time: Date): string {
  const month = String(time.getMonth() + 1).padStart(2, '0')
  const day = String(time.getDate()).padStart(2, '0')
  return `${time.getFullYear()}/${month}/${day}`
}

export function formatFollowers(count: number | null): string {
  if (count === null) {
    return ''
  }
  if (count >= 10000) {
    const man = count / 10000
    return `${man >= 100 ? Math.round(man) : man.toFixed(1).replace(/\.0$/, '')}万`
  }
  return count.toLocaleString('ja-JP')
}

/**
 * カードに出す場所の説明を、「店名（エリア）」の部分（head）とジャンル（category）に分けたもの。
 * 店名がなければ head はエリアだけ。分からない項目は空文字。
 */
export function placeLabelParts(place: ExtractedPlace): { head: string; category: string } {
  const head = place.name
    ? place.area
      ? `${place.name}（${place.area}）`
      : place.name
    : (place.area ?? '')
  return { head, category: place.category ?? '' }
}

/** カードに出す場所の説明。「店名（エリア）・ジャンル」の形で、分からない項目は省く。 */
export function describePlace(place: ExtractedPlace): string {
  const { head, category } = placeLabelParts(place)
  if (!category) {
    return head
  }
  return head ? `${head}・${category}` : category
}

/** かな（ひらがな・カタカナ・長音）だけでできた括弧書き。全角・半角の括弧の両方。 */
const KANA_ONLY_PARENTHESES = /[（(][ぁ-ゖァ-ヺｦ-ﾟー]+[）)]/g

/** 検索語から読み仮名の括弧書きを外し、空白を詰める。 */
function withoutReading(text: string): string {
  return text.replace(KANA_ONLY_PARENTHESES, ' ').replace(/\s+/g, ' ').trim()
}

/**
 * 場所を Google マップで検索する URL。検索語は「店名 エリア」（エリアがなければ店名だけ）で、
 * ジャンルは入れない。店名がなければ場所が決まらないので null（リンクを付けない）。
 *
 * Google Places API は使わない。検索で外れる場所は、抽出で名前が崩れたものやエリアのないものが多く、
 * 同じ店名とエリアを渡しても直らないので、キー・課金・規約の手間に見合わない（検証は Issue #33）。
 */
export function mapsSearchUrl(place: ExtractedPlace): string | null {
  const name = place.name ? withoutReading(place.name) : ''
  if (!name) {
    return null
  }
  const area = place.area ? withoutReading(place.area) : ''
  const query = area ? `${name} ${area}` : name
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`
}
