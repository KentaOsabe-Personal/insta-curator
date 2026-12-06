import {
  DtoError,
  asArray,
  asRecord,
  readNullableString,
  readNumber,
  readString,
} from './dtoGuards'

/** high はキャプションに明記、low はハッシュタグ・ユーザー名・文脈からの推測。 */
export type PlaceConfidence = 'high' | 'low'

/** 投稿で紹介されている場所（実際に行ける店や施設）。分からない項目は null。 */
export type ExtractedPlace = {
  name: string | null
  area: string | null
  category: string | null
  confidence: PlaceConfidence
}

/** pending は未抽出と抽出中の両方。refused はモデルが応答を拒否した（読み取れなかった）。 */
export type ExtractionStatus = 'pending' | 'ok' | 'refused'

/** 投稿の場所の抽出結果。場所はキャプションに出てくる順。 */
export type PlaceExtraction = {
  status: ExtractionStatus
  places: ExtractedPlace[]
}

/** 抽出の API の 1 回分の結果。 */
export type ExtractionRun = {
  /** 今回の呼び出しで抽出を終えた（成功か refusal になった）件数。 */
  extracted: number
  /** 残りの未抽出の件数。 */
  remaining: number
}

const STATUSES: readonly string[] = ['pending', 'ok', 'refused'] satisfies ExtractionStatus[]

function readNullableField(record: Record<string, unknown>, key: string): string | null {
  // 項目がないのは null（分からない）とは区別し、形式の誤りとして扱う。
  if (!(key in record)) {
    throw new DtoError(`${key} がありません`)
  }
  return readNullableString(record, key)
}

function parsePlace(item: unknown): ExtractedPlace {
  const place = asRecord(item, 'place')
  const confidence = readString(place, 'confidence')
  if (confidence !== 'high' && confidence !== 'low') {
    throw new DtoError('confidence が high / low ではありません')
  }
  return {
    name: readNullableField(place, 'name'),
    area: readNullableField(place, 'area'),
    category: readNullableField(place, 'category'),
    confidence,
  }
}

export function parseExtraction(value: unknown): PlaceExtraction {
  const record = asRecord(value, 'extraction')
  const status = readString(record, 'status')
  if (!STATUSES.includes(status)) {
    throw new DtoError('extraction の status が pending / ok / refused ではありません')
  }
  return {
    status: status as ExtractionStatus,
    places: asArray(record.places, 'places').map(parsePlace),
  }
}

export function parseExtractionRun(value: unknown): ExtractionRun {
  const record = asRecord(value, 'extraction run')
  return {
    extracted: readNumber(record, 'extracted'),
    remaining: readNumber(record, 'remaining'),
  }
}
