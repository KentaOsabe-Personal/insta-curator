import { asArray, asRecord, readNumber, readString } from './dtoGuards'

/** 公開中のストーリー 1 件。キャプションと URL は、無ければ空文字。 */
export type Story = {
  id: number
  mediaId: string
  caption: string
  permalink: string
  mediaType: string
  mediaUrl: string
  thumbnailUrl: string
  /** 動画を中継する API のパス。動画でない、または再生できないときは空文字。 */
  videoUrl: string
  postedAt: string
}

/** 公開中のストーリーがあるアカウント。stories は古い順。 */
export type StoryAccount = {
  accountId: number
  username: string
  profilePictureUrl: string
  stories: Story[]
}

function parseStory(item: unknown): Story {
  const story = asRecord(item, 'story')
  return {
    id: readNumber(story, 'id'),
    mediaId: readString(story, 'mediaId'),
    caption: readString(story, 'caption'),
    permalink: readString(story, 'permalink'),
    mediaType: readString(story, 'mediaType'),
    mediaUrl: readString(story, 'mediaUrl'),
    thumbnailUrl: readString(story, 'thumbnailUrl'),
    videoUrl: readString(story, 'videoUrl'),
    postedAt: readString(story, 'postedAt'),
  }
}

export function parseStoryAccounts(value: unknown): StoryAccount[] {
  return asArray(value, 'stories response').map((item) => {
    const account = asRecord(item, 'story account')
    return {
      accountId: readNumber(account, 'accountId'),
      username: readString(account, 'username'),
      profilePictureUrl: readString(account, 'profilePictureUrl'),
      stories: asArray(account.stories, 'stories').map(parseStory),
    }
  })
}
