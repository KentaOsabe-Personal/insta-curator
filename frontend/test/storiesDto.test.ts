import { DtoError } from '../src/dtoGuards'
import { parseStoryAccounts } from '../src/storiesDto'

const story = {
  id: 10,
  mediaId: 's1',
  caption: '限定麺',
  permalink: 'https://www.instagram.com/stories/ramen/1',
  mediaType: 'VIDEO',
  mediaUrl: 'https://cdn.example/s1.mp4',
  thumbnailUrl: 'https://cdn.example/s1.jpg',
  videoUrl: '/api/stories/10/video',
  postedAt: '2026-12-22T10:00:00+09:00',
}
const account = { accountId: 1, username: 'ramen', profilePictureUrl: '', stories: [story] }

describe('parseStoryAccounts', () => {
  // テストケース: アカウント 1 件の応答と、0 件の応答
  // 期待値: 値をそのまま取り出せる
  it('parses accounts with stories', () => {
    expect(parseStoryAccounts([account])).toEqual([account])
    expect(parseStoryAccounts([])).toEqual([])
  })

  // テストケース: 配列でない、ストーリーが無い、項目が無い・型が違う
  // 期待値: DtoError で拒否する
  it('rejects malformed responses', () => {
    const { videoUrl: _omitted, ...withoutVideoUrl } = story
    for (const invalid of [
      null,
      { accounts: [] },
      [{ ...account, stories: undefined }],
      [{ ...account, accountId: '1' }],
      [{ ...account, stories: [withoutVideoUrl] }],
      [{ ...account, stories: [{ ...story, postedAt: 1 }] }],
    ]) {
      expect(() => parseStoryAccounts(invalid)).toThrow(DtoError)
    }
  })
})
