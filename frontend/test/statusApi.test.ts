import { DtoError } from '../src/dtoGuards'
import { describeTokenWarning, parseStatus } from '../src/statusApi'

const baseStatus = { mode: 'graph', minFetchIntervalMinutes: 30, mediaLimit: 12 }

describe('parseStatus', () => {
  // テストケース: トークンの状態つき・なし（デモモード）の status を検証する
  // 期待値: token をそのまま、または null として取り出せる
  it('parses token status', () => {
    const token = { isValid: true, expiresAt: '2027-01-01T09:00:00+09:00' }
    expect(parseStatus({ ...baseStatus, token }).token).toEqual(token)
    expect(
      parseStatus({ ...baseStatus, token: { isValid: false, expiresAt: null } }).token,
    ).toEqual({ isValid: false, expiresAt: null })
    expect(parseStatus({ ...baseStatus, mode: 'fake', token: null }).token).toBeNull()
  })

  // テストケース: token の型が不正な status を検証する
  // 期待値: DtoError で拒否する
  it('rejects malformed token status', () => {
    expect(() =>
      parseStatus({ ...baseStatus, token: { isValid: 'yes', expiresAt: null } }),
    ).toThrow(DtoError)
    expect(() => parseStatus({ ...baseStatus, token: 'ok' })).toThrow(DtoError)
  })
})

describe('describeTokenWarning', () => {
  const now = new Date('2026-12-05T12:00:00+09:00')

  // テストケース: 期限まで余裕があるトークン、期限のないトークン、確認できなかった場合
  // 期待値: 警告しない
  it('returns null when no warning is needed', () => {
    expect(
      describeTokenWarning({ isValid: true, expiresAt: '2027-01-01T09:00:00+09:00' }, now),
    ).toBeNull()
    expect(describeTokenWarning({ isValid: true, expiresAt: null }, now)).toBeNull()
    expect(describeTokenWarning(null, now)).toBeNull()
  })

  // テストケース: 期限まで7日以内のトークン
  // 期待値: 期限の日付と残り日数（切り上げ）を含む警告を返す
  it('warns when the token expires soon', () => {
    const warning = describeTokenWarning(
      { isValid: true, expiresAt: '2026-12-10T09:00:00+09:00' },
      now,
    )
    expect(warning).toContain('2026/12/10')
    expect(warning).toContain('あと5日')
    expect(
      describeTokenWarning({ isValid: true, expiresAt: '2026-12-12T12:00:00+09:00' }, now),
    ).toContain('あと7日')
    expect(
      describeTokenWarning({ isValid: true, expiresAt: '2026-12-12T12:00:01+09:00' }, now),
    ).toBeNull()
  })

  // テストケース: 無効なトークン、期限を過ぎたトークン
  // 期待値: 更新を促す警告を返す
  it('warns when the token is invalid or expired', () => {
    expect(describeTokenWarning({ isValid: false, expiresAt: null }, now)).toContain('無効')
    expect(
      describeTokenWarning({ isValid: true, expiresAt: '2026-12-05T11:00:00+09:00' }, now),
    ).toContain('無効')
  })
})
