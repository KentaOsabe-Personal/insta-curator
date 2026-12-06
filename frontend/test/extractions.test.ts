import type { ExtractionRun, PlaceExtraction } from '../src/extractionsDto'
import {
  extractUntilDone,
  hasPendingExtraction,
  shouldContinueExtracting,
  withExtraction,
} from '../src/extractions'

const pending: PlaceExtraction = { status: 'pending', places: [] }
const done: PlaceExtraction = {
  status: 'ok',
  places: [{ name: '煮干し屋', area: '恵比寿', category: 'ラーメン', confidence: 'high' }],
}

describe('shouldContinueExtracting', () => {
  // テストケース: 残りがあって進んだ、残りが 0、1 件も進まなかった、の 3 通り
  // 期待値: 残りがあって 1 件以上進んだときだけ続ける
  it('continues only while there is progress and work left', () => {
    expect(shouldContinueExtracting({ extracted: 10, remaining: 5 })).toBe(true)
    expect(shouldContinueExtracting({ extracted: 3, remaining: 0 })).toBe(false)
    expect(shouldContinueExtracting({ extracted: 0, remaining: 5 })).toBe(false)
  })
})

describe('extractUntilDone', () => {
  const runner = (results: ExtractionRun[]) => {
    const queue = [...results]
    return vi.fn(() => {
      const next = queue.shift()
      return next ? Promise.resolve(next) : Promise.reject(new Error('呼びすぎ'))
    })
  }

  // テストケース: 残りが 15 → 5 → 0 と減っていく
  // 期待値: 3 回呼び、結果が返るたびに onResult が呼ばれる
  it('repeats until nothing is left', async () => {
    const run = runner([
      { extracted: 10, remaining: 15 },
      { extracted: 10, remaining: 5 },
      { extracted: 5, remaining: 0 },
    ])
    const onResult = vi.fn()
    await extractUntilDone(run, onResult)
    expect(run).toHaveBeenCalledTimes(3)
    expect(onResult.mock.calls.map(([result]) => result as ExtractionRun)).toEqual([
      { extracted: 10, remaining: 15 },
      { extracted: 10, remaining: 5 },
      { extracted: 5, remaining: 0 },
    ])
  })

  // テストケース: 2 回目の呼び出しで 1 件も進まない（API の障害など）
  // 期待値: 残りがあっても 2 回で止まる
  it('stops when a run makes no progress', async () => {
    const run = runner([
      { extracted: 10, remaining: 20 },
      { extracted: 0, remaining: 20 },
    ])
    await extractUntilDone(run, vi.fn())
    expect(run).toHaveBeenCalledTimes(2)
  })
})

describe('hasPendingExtraction', () => {
  // テストケース: 抽出を終えた投稿だけの一覧と、未抽出の投稿を含む一覧
  // 期待値: 未抽出を含むときだけ true
  it('detects pending posts', () => {
    expect(hasPendingExtraction([{ extraction: done }, { extraction: pending }])).toBe(true)
    expect(hasPendingExtraction([{ extraction: done }])).toBe(false)
    expect(hasPendingExtraction([])).toBe(false)
  })
})

describe('withExtraction', () => {
  // テストケース: 読み込み直した抽出結果に、同じ media_id がある投稿とない投稿
  // 期待値: ある投稿は抽出結果だけが置き換わり、ない投稿はそのまま（同じオブジェクト）
  it('replaces the extraction by media id', () => {
    const post = { mediaId: 'm1', caption: '濃厚煮干し', extraction: pending }
    const fresh = new Map([['m1', done]])
    expect(withExtraction(post, fresh)).toEqual({ ...post, extraction: done })
    const other = { mediaId: 'm2', caption: '', extraction: pending }
    expect(withExtraction(other, fresh)).toBe(other)
  })
})
