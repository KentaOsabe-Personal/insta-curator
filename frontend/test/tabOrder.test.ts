import { describe, expect, it } from 'vitest'
import { insertionIndex, moveTo, orderTabs, sameOrder } from '../src/tabOrder'

describe('insertionIndex', () => {
  // テストケース: ほかのタブの中心が 50, 150, 250 にあるとき、指の位置を変える
  // 期待値: 指より左にある中心の数が、入れる位置になる
  it('指より左にあるタブの数を返す', () => {
    const centers = [50, 150, 250]
    expect(insertionIndex(centers, 10)).toBe(0)
    expect(insertionIndex(centers, 100)).toBe(1)
    expect(insertionIndex(centers, 249)).toBe(2)
    expect(insertionIndex(centers, 400)).toBe(3)
  })
})

describe('moveTo', () => {
  // テストケース: [1, 2, 3, 4] の 2 を先頭・末尾・範囲外へ動かす
  // 期待値: ほかのタブの順を保ったまま 2 だけが動き、範囲外は端に寄せる
  it('ドラッグしたタブだけを動かす', () => {
    expect(moveTo([1, 2, 3, 4], 2, 0)).toEqual([2, 1, 3, 4])
    expect(moveTo([1, 2, 3, 4], 2, 3)).toEqual([1, 3, 4, 2])
    expect(moveTo([1, 2, 3, 4], 2, 1)).toEqual([1, 2, 3, 4])
    expect(moveTo([1, 2, 3, 4], 2, 99)).toEqual([1, 3, 4, 2])
    expect(moveTo([1, 2, 3, 4], 2, -1)).toEqual([2, 1, 3, 4])
  })
})

describe('sameOrder', () => {
  it('同じ id が同じ順に並んでいるときだけ true', () => {
    expect(sameOrder([1, 2, 3], [1, 2, 3])).toBe(true)
    expect(sameOrder([1, 2, 3], [1, 3, 2])).toBe(false)
    expect(sameOrder([1, 2], [1, 2, 3])).toBe(false)
  })
})

describe('orderTabs', () => {
  const food = { id: 1, name: 'ご飯' }
  const fashion = { id: 2, name: '服' }
  const cafe = { id: 3, name: 'カフェ' }

  // テストケース: id の並びどおりに並べ、並びにないタブと、もうないタブの id を混ぜる
  // 期待値: 並びのとおりに並び、並びにないタブは末尾に残り、ない id は無視される
  it('id の並びのとおりに並べる', () => {
    expect(orderTabs([food, fashion, cafe], [3, 1, 2])).toEqual([cafe, food, fashion])
    expect(orderTabs([food, fashion, cafe], [2, 99])).toEqual([fashion, food, cafe])
  })
})
