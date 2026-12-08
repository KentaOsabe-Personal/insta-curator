import { describe, expect, it } from 'vitest'
import { placeMenu } from '../src/TabMenu'

const menu = { width: 192, height: 100 }

describe('placeMenu', () => {
  it('画面下部のタブ（スマホ）ではタブの上に出す', () => {
    const position = placeMenu({ top: 760, bottom: 808, left: 40 }, menu, {
      width: 375,
      height: 812,
    })
    expect(position).toEqual({ top: 760 - 100 - 8, left: 40 })
  })

  it('画面上部のタブ（PC）ではタブの下に出す', () => {
    const position = placeMenu({ top: 0, bottom: 44, left: 300 }, menu, {
      width: 1280,
      height: 800,
    })
    expect(position).toEqual({ top: 44 + 8, left: 300 })
  })

  it('右端のタブでは、画面からはみ出さないよう左へ寄せる', () => {
    const position = placeMenu({ top: 760, bottom: 808, left: 330 }, menu, {
      width: 375,
      height: 812,
    })
    expect(position.left).toBe(375 - 192 - 8)
  })

  it('横スクロールで左へ隠れかけたタブでも、画面の左端より外には出さない', () => {
    const position = placeMenu({ top: 760, bottom: 808, left: -20 }, menu, {
      width: 375,
      height: 812,
    })
    expect(position.left).toBe(8)
  })
})
