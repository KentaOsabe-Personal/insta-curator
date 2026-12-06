import { parseExtractionRun } from './extractionsDto'
import type { ExtractionRun } from './extractionsDto'
import { requestJson } from './httpClient'

/** 未抽出の投稿を新しい順に少しずつ抽出する。1 回で最大 10 件ほど。 */
export async function runExtractions(): Promise<ExtractionRun> {
  return parseExtractionRun(await requestJson('/api/extractions/run', { method: 'POST' }))
}
