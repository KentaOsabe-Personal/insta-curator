import { keepsInSavedList, needsUnsaveConfirm, toSavedMark } from '../src/savedPosts'

describe('needsUnsaveConfirm', () => {
  // テストケース: 投稿一覧のカードの ★ で、メモのある保存・ない保存を解除する
  // 期待値: メモがあるときだけ確認する
  it('confirms in the feed only when there is a memo', () => {
    expect(needsUnsaveConfirm({ hasMemo: true }, 'feed')).toBe(true)
    expect(needsUnsaveConfirm({ hasMemo: false }, 'feed')).toBe(false)
  })

  // テストケース: 保存一覧の「解除」で、メモのある保存・ない保存を解除する
  // 期待値: メモの有無にかかわらず確認する
  it('always confirms in the saved list', () => {
    expect(needsUnsaveConfirm({ hasMemo: true }, 'savedList')).toBe(true)
    expect(needsUnsaveConfirm({ hasMemo: false }, 'savedList')).toBe(true)
  })
})

describe('keepsInSavedList', () => {
  // テストケース: 状態の絞り込み（気になる・済み・すべて）と、保存の状態の組み合わせ
  // 期待値: 絞り込み中の状態から外れた保存だけが一覧から消える
  it('drops saved posts that no longer match the status filter', () => {
    expect(keepsInSavedList('want', 'want')).toBe(true)
    expect(keepsInSavedList('done', 'want')).toBe(false)
    expect(keepsInSavedList('done', 'done')).toBe(true)
    expect(keepsInSavedList('want', 'done')).toBe(false)
    expect(keepsInSavedList('want', 'all')).toBe(true)
    expect(keepsInSavedList('done', 'all')).toBe(true)
  })
})

describe('toSavedMark', () => {
  // テストケース: メモのある保存・空のメモの保存
  // 期待値: 投稿一覧のカードに付ける { id, hasMemo } になる
  it('derives the feed mark from a saved post', () => {
    expect(toSavedMark({ id: 3, memo: '金曜に行く' })).toEqual({ id: 3, hasMemo: true })
    expect(toSavedMark({ id: 4, memo: '' })).toEqual({ id: 4, hasMemo: false })
  })
})
