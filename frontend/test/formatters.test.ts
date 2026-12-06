import type { ExtractedPlace } from '../src/extractionsDto'
import {
  describePlace,
  formatFollowers,
  formatRelativeTime,
  mapsSearchUrl,
} from '../src/formatters'
import { previewImageUrl } from '../src/postsDto'
import type { Post } from '../src/postsDto'

describe('formatRelativeTime', () => {
  const now = new Date('2026-11-16T12:00:00+09:00')

  // テストケース: 現在時刻からの差が異なる複数の時刻を渡す
  // 期待値: 分・時間・日単位の相対表記、1週間以上は日付になる
  it('formats relative times', () => {
    expect(formatRelativeTime('2026-11-16T11:59:30+09:00', now)).toBe('たった今')
    expect(formatRelativeTime('2026-11-16T11:45:00+09:00', now)).toBe('15分前')
    expect(formatRelativeTime('2026-11-16T09:00:00+09:00', now)).toBe('3時間前')
    expect(formatRelativeTime('2026-11-14T12:00:00+09:00', now)).toBe('2日前')
    expect(formatRelativeTime('2026-11-01T12:00:00+09:00', now)).toBe('2026/11/01')
    expect(formatRelativeTime('invalid', now)).toBe('')
  })
})

describe('formatFollowers', () => {
  // テストケース: 1万未満・1万以上・100万以上・null を渡す
  // 期待値: 桁区切り、万単位（小数1桁、末尾 .0 は省略）、空文字になる
  it('formats follower counts', () => {
    expect(formatFollowers(9876)).toBe('9,876')
    expect(formatFollowers(12345)).toBe('1.2万')
    expect(formatFollowers(30000)).toBe('3万')
    expect(formatFollowers(1234567)).toBe('123万')
    expect(formatFollowers(null)).toBe('')
  })
})

describe('previewImageUrl', () => {
  const base: Post = {
    id: 1,
    accountId: 1,
    username: 'a',
    mediaId: 'm',
    caption: '',
    permalink: '',
    mediaType: 'IMAGE',
    mediaUrl: 'https://cdn.example/image.jpg',
    thumbnailUrl: '',
    videoUrl: '',
    postedAt: '2026-11-16T00:00:00Z',
    children: [],
    saved: null,
    extraction: { status: 'pending', places: [] },
  }

  // テストケース: 画像・動画・media_url 欠落の投稿を渡す
  // 期待値: 画像は media_url、動画はサムネイル、欠落時は空文字になる
  it('chooses a preview image', () => {
    expect(previewImageUrl(base)).toBe('https://cdn.example/image.jpg')
    expect(
      previewImageUrl({
        ...base,
        mediaType: 'VIDEO',
        mediaUrl: 'https://cdn.example/v.mp4',
        thumbnailUrl: 'https://cdn.example/t.jpg',
      }),
    ).toBe('https://cdn.example/t.jpg')
    expect(previewImageUrl({ ...base, mediaUrl: '' })).toBe('')
  })
})

describe('describePlace', () => {
  const place = (fields: Partial<ExtractedPlace>): ExtractedPlace => ({
    name: null,
    area: null,
    category: null,
    ...fields,
  })

  // テストケース: 店名・エリア・ジャンルのそろい方が違う場所
  // 期待値: 「店名（エリア）・ジャンル」の形で、分からない項目は省く。何も分からなければ空文字
  it('formats name, area and category', () => {
    expect(describePlace(place({ name: '大衆酒場A', area: '三軒茶屋', category: '居酒屋' }))).toBe(
      '大衆酒場A（三軒茶屋）・居酒屋',
    )
    expect(describePlace(place({ name: '立ち飲みB' }))).toBe('立ち飲みB')
    expect(describePlace(place({ name: '立ち飲みB', category: '立ち飲み' }))).toBe(
      '立ち飲みB・立ち飲み',
    )
    expect(describePlace(place({ area: '恵比寿', category: 'ラーメン' }))).toBe('恵比寿・ラーメン')
    expect(describePlace(place({ category: 'ラーメン' }))).toBe('ラーメン')
    expect(describePlace(place({}))).toBe('')
  })
})

describe('mapsSearchUrl', () => {
  const place = (fields: Partial<ExtractedPlace>): ExtractedPlace => ({
    name: null,
    area: null,
    category: null,
    ...fields,
  })
  const query = (url: string | null) =>
    url === null ? null : new URL(url).searchParams.get('query')

  // テストケース: 店名とエリアがある場所
  // 期待値: 「店名 エリア」で検索する Google マップの検索 URL
  it('searches by name and area', () => {
    expect(mapsSearchUrl(place({ name: '大衆酒場A', area: '三軒茶屋' }))).toBe(
      'https://www.google.com/maps/search/?api=1&query=%E5%A4%A7%E8%A1%86%E9%85%92%E5%A0%B4A%20%E4%B8%89%E8%BB%92%E8%8C%B6%E5%B1%8B',
    )
    expect(query(mapsSearchUrl(place({ name: '大衆酒場A', area: '三軒茶屋' })))).toBe(
      '大衆酒場A 三軒茶屋',
    )
  })

  // テストケース: エリアがない場所と、ジャンルがある場所
  // 期待値: エリアがなければ店名だけで検索し、ジャンルは検索語に入らない
  it('searches by name only when area is missing, without category', () => {
    expect(query(mapsSearchUrl(place({ name: '立ち飲みB' })))).toBe('立ち飲みB')
    expect(query(mapsSearchUrl(place({ name: '立ち飲みB', category: '立ち飲み' })))).toBe(
      '立ち飲みB',
    )
    expect(
      query(mapsSearchUrl(place({ name: '大衆酒場A', area: '三軒茶屋', category: '居酒屋' }))),
    ).toBe('大衆酒場A 三軒茶屋')
  })

  // テストケース: 店名がない場所（エリアやジャンルだけ、全部 null）
  // 期待値: 店が決まらないのでリンクを付けない（null）
  it('returns null without a name', () => {
    expect(mapsSearchUrl(place({ area: '恵比寿', category: 'ラーメン' }))).toBeNull()
    expect(mapsSearchUrl(place({ category: 'ラーメン' }))).toBeNull()
    expect(mapsSearchUrl(place({}))).toBeNull()
  })

  // テストケース: 店名にかな（ひらがな・カタカナ・長音）だけの括弧書きが付いた場所（全角・半角）
  // 期待値: 読み仮名の括弧書きを外して検索する
  it('drops kana-only parentheses from the name', () => {
    expect(query(mapsSearchUrl(place({ name: '炎縁（ひのえん）', area: '新宿' })))).toBe(
      '炎縁 新宿',
    )
    expect(query(mapsSearchUrl(place({ name: '炎縁(ひのえん)', area: '新宿' })))).toBe('炎縁 新宿')
    expect(query(mapsSearchUrl(place({ name: 'Cache-Cache(カシュカシュ)' })))).toBe('Cache-Cache')
    expect(query(mapsSearchUrl(place({ name: 'コーヒー店 (コーヒーテン) 本店' })))).toBe(
      'コーヒー店 本店',
    )
  })

  // テストケース: かな以外の文字を含む括弧書きが付いた場所
  // 期待値: 店舗を区別する情報なので、括弧書きを残して検索する
  it('keeps parentheses that contain non-kana characters', () => {
    expect(query(mapsSearchUrl(place({ name: 'ビームス ジャパン（新宿）' })))).toBe(
      'ビームス ジャパン（新宿）',
    )
    expect(query(mapsSearchUrl(place({ name: 'MOSCOT (Luxembourg)', area: 'Paris' })))).toBe(
      'MOSCOT (Luxembourg) Paris',
    )
  })

  // テストケース: エリアにかなだけの括弧書きが付いた場所
  // 期待値: エリアの側も読み仮名を外し、外して空になったら店名だけで検索する
  it('drops kana-only parentheses from the area', () => {
    expect(query(mapsSearchUrl(place({ name: '炎縁', area: '新宿（しんじゅく）' })))).toBe(
      '炎縁 新宿',
    )
    expect(query(mapsSearchUrl(place({ name: '炎縁', area: '（しんじゅく）' })))).toBe('炎縁')
  })

  // テストケース: 店名がかなだけの括弧書きだけでできた場所
  // 期待値: 外すと店名が空になるので、店名がないものとしてリンクを付けない（null）
  it('returns null when the name is only a kana reading', () => {
    expect(mapsSearchUrl(place({ name: '（ひのえん）', area: '新宿' }))).toBeNull()
    expect(mapsSearchUrl(place({ name: ' (カシュカシュ) ' }))).toBeNull()
  })

  // テストケース: `&`、`#`、`/`、`?`、空白を含む店名とエリア
  // 期待値: URL エンコードされて名前が途中で切れず、query を解析すると元の検索語に戻る
  it('encodes symbols in the query', () => {
    const url = mapsSearchUrl(place({ name: 'Tom & Jerry #2 Bar/Cafe?', area: 'New York' }))
    expect(url).toBe(
      'https://www.google.com/maps/search/?api=1&query=Tom%20%26%20Jerry%20%232%20Bar%2FCafe%3F%20New%20York',
    )
    expect(query(url)).toBe('Tom & Jerry #2 Bar/Cafe? New York')
    expect(new URL(url ?? '').hash).toBe('')
  })
})
