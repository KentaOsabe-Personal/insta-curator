import { useEffect, useRef, useState } from 'react'
import Avatar from './Avatar'
import { hasUnseenStory, openStories, orderStoryAccounts } from './stories'
import type { SeenStories, StoryPlayback } from './stories'
import type { Story, StoryAccount } from './storiesDto'
import StoryViewer from './StoryViewer'

type Props = {
  accounts: StoryAccount[]
  seen: SeenStories
  onSeen: (story: Story) => void
}

/** 見る画面を開いている間の状態。列の並びと輪の色も、開いたときのまま変えない。 */
type Viewing = {
  openedAccountId: number
  row: StoryAccount[]
  seen: SeenStories
  playback: StoryPlayback
}

/** 公開中のストーリーがあるアカウントのアイコンの列と、押すと開く見る画面。1 件も無ければ何も出さない。 */
export default function StoryRow({ accounts, seen, onSeen }: Props) {
  const [viewing, setViewing] = useState<Viewing | null>(null)
  const buttonsRef = useRef(new Map<number, HTMLButtonElement>())
  const returnFocusToRef = useRef<number | null>(null)

  const row = viewing?.row ?? orderStoryAccounts(accounts, seen)
  const rowSeen = viewing?.seen ?? seen

  // 閉じると列が並べ替わるので、並べ替えたあとで、開いたアイコンにフォーカスを戻す。
  useEffect(() => {
    if (viewing === null && returnFocusToRef.current !== null) {
      buttonsRef.current.get(returnFocusToRef.current)?.focus({ preventScroll: true })
      returnFocusToRef.current = null
    }
  }, [viewing])

  const open = (accountId: number) => {
    const playback = openStories(row, accountId, seen)
    if (playback === null) {
      return
    }
    // 同時に鳴るのを 1 本にするため、カードで再生中の動画を止める。
    document.querySelectorAll('video').forEach((video) => {
      video.pause()
    })
    setViewing({ openedAccountId: accountId, row, seen, playback })
  }

  const close = () => {
    returnFocusToRef.current = viewing?.openedAccountId ?? null
    setViewing(null)
  }

  if (row.length === 0) {
    return null
  }

  return (
    <>
      {/* 輪が切れないように、スクロールする箱の内側に余白を取る。 */}
      <ul
        aria-label="ストーリー"
        className="mb-3 flex gap-1.5 overflow-x-auto overscroll-x-contain p-1"
      >
        {row.map((account) => {
          const unseen = hasUnseenStory(account, rowSeen)
          return (
            <li key={account.accountId} className="shrink-0">
              <button
                ref={(button) => {
                  if (button) {
                    buttonsRef.current.set(account.accountId, button)
                  } else {
                    buttonsRef.current.delete(account.accountId)
                  }
                }}
                type="button"
                onClick={() => open(account.accountId)}
                aria-label={`@${account.username} のストーリー（${unseen ? '未読あり' : 'すべて既読'}）`}
                className="flex w-18 flex-col items-center gap-1 rounded-lg p-1 focus-visible:outline-2 focus-visible:outline-accent"
              >
                <span
                  className={`rounded-full border-3 p-0.5 ${unseen ? 'border-accent' : 'border-line'}`}
                >
                  <Avatar
                    username={account.username}
                    profilePictureUrl={account.profilePictureUrl}
                    size="lg"
                  />
                </span>
                <span
                  className={`w-full truncate text-center text-xs ${unseen ? 'font-semibold' : 'text-muted'}`}
                >
                  {account.username}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      {viewing && (
        <StoryViewer
          playback={viewing.playback}
          onMove={(playback) => setViewing({ ...viewing, playback })}
          onClose={close}
          onSeen={onSeen}
        />
      )}
    </>
  )
}
