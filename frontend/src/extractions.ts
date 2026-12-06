import type { ExtractionRun, PlaceExtraction } from './extractionsDto'

/**
 * 抽出の API をもう一度呼ぶか。残りが 0 か、1 回で 1 件も進まなかった（API の障害など）ら止める。
 * 止めたあとは、次の取得のあとに再開する。
 */
export function shouldContinueExtracting(run: ExtractionRun): boolean {
  return run.remaining > 0 && run.extracted > 0
}

/** 抽出の API を、止める条件になるまで繰り返し呼ぶ。結果が返るたびに onResult を呼ぶ。 */
export async function extractUntilDone(
  run: () => Promise<ExtractionRun>,
  onResult: (result: ExtractionRun) => void,
): Promise<void> {
  for (;;) {
    const result = await run()
    onResult(result)
    if (!shouldContinueExtracting(result)) {
      return
    }
  }
}

/** 一覧に未抽出（抽出中を含む）の投稿があるか。なければ抽出結果を読み込み直さなくてよい。 */
export function hasPendingExtraction(items: { extraction: PlaceExtraction }[]): boolean {
  return items.some((item) => item.extraction.status === 'pending')
}

/** 読み込み直した抽出結果（media_id ごと）で、投稿の抽出結果だけを置き換える。なければそのまま返す。 */
export function withExtraction<T extends { mediaId: string; extraction: PlaceExtraction }>(
  item: T,
  fresh: ReadonlyMap<string, PlaceExtraction>,
): T {
  const extraction = fresh.get(item.mediaId)
  return extraction === undefined ? item : { ...item, extraction }
}
