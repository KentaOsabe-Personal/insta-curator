import { DtoError } from '../src/dtoGuards'
import { parseExtraction, parseExtractionRun } from '../src/extractionsDto'

const highPlace = { name: '大衆酒場A', area: '三軒茶屋', category: '居酒屋', confidence: 'high' }
const lowPlace = { name: '立ち飲みB', area: null, category: null, confidence: 'low' }

describe('parseExtraction', () => {
  // テストケース: 場所 2 件の成功、場所 0 件の成功、refusal、未抽出
  // 期待値: 状態と場所（分からない項目は null）を順序どおりそのまま取り出せる
  it('parses each status', () => {
    for (const extraction of [
      { status: 'ok', places: [highPlace, lowPlace] },
      { status: 'ok', places: [] },
      { status: 'refused', places: [] },
      { status: 'pending', places: [] },
    ]) {
      expect(parseExtraction(extraction)).toEqual(extraction)
    }
  })

  // テストケース: 状態が未知の値、places が配列でない、場所の項目の型が違う・項目がない、
  //             confidence が不正
  // 期待値: DtoError で拒否する
  it('rejects malformed extractions', () => {
    const { area: _omitted, ...withoutArea } = highPlace
    for (const invalid of [
      null,
      { status: 'extracting', places: [] },
      { status: 'ok' },
      { status: 'ok', places: {} },
      { status: 'ok', places: [{ ...highPlace, name: 1 }] },
      { status: 'ok', places: [withoutArea] },
      { status: 'ok', places: [{ ...highPlace, confidence: 'medium' }] },
    ]) {
      expect(() => parseExtraction(invalid)).toThrow(DtoError)
    }
  })
})

describe('parseExtractionRun', () => {
  // テストケース: 抽出の API の応答と、件数が数値でない応答
  // 期待値: 件数を取り出し、不正なら DtoError
  it('parses run results', () => {
    expect(parseExtractionRun({ extracted: 10, remaining: 2 })).toEqual({
      extracted: 10,
      remaining: 2,
    })
    expect(() => parseExtractionRun({ extracted: '10', remaining: 2 })).toThrow(DtoError)
    expect(() => parseExtractionRun({ extracted: 10 })).toThrow(DtoError)
  })
})
