import { useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import TabDialog from './TabDialog'
import type { TabDialogState } from './TabDialog'
import TabMenu from './TabMenu'
import type { Tab } from './tabsDto'

type Props = {
  tabs: Tab[]
  selectedTabId: number | null
  /** 保存一覧を開いているか。開いている間は、どのタブも選択中として扱わない。 */
  savedOpen: boolean
  onSelect: (tabId: number) => void
  onOpenSaved: () => void
  onCreate: (name: string) => Promise<void>
  onRename: (tab: Tab, name: string) => Promise<void>
  onDelete: (tab: Tab) => Promise<void>
}

// スマホでタブを長押ししたとみなすまでの時間（ms）と、長押しをやめたとみなす指のずれ（px）
const LONG_PRESS_MS = 500
const LONG_PRESS_SLOP = 10

type Menu = { tab: Tab; anchor: DOMRect }
type Press = { x: number; y: number; timer: number }

export default function TabBar(props: Props) {
  // window.prompt / confirm はアプリ内ブラウザなどで無効化されていることがあるため、すべて画面内で入力・確認する。
  const [dialog, setDialog] = useState<TabDialogState | null>(null)
  const [menu, setMenu] = useState<Menu | null>(null)
  const pressRef = useRef<Press | null>(null)
  // 長押しでメニューを開いたタブ。指を離したときのクリックでタブが切り替わらないようにする。
  const longPressedTabIdRef = useRef<number | null>(null)

  // タブが多くて横スクロールしているとき、選んだタブ（新しく作ったタブを含む）が隠れないように寄せる。
  const navRef = useRef<HTMLElement>(null)
  useEffect(() => {
    const active = navRef.current?.querySelector('[aria-current="page"]')
    active?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [props.selectedTabId, props.savedOpen, props.tabs])

  const openMenu = (tab: Tab, button: HTMLElement) => {
    setMenu({ tab, anchor: button.getBoundingClientRect() })
  }

  const cancelPress = () => {
    if (pressRef.current) {
      window.clearTimeout(pressRef.current.timer)
      pressRef.current = null
    }
  }

  // PC の右クリックは contextmenu で受ける。iOS の Safari は長押しで contextmenu を出さないので、
  // タッチ（とペン）は押している時間を自分で測る。
  const startPress = (event: PointerEvent<HTMLButtonElement>, tab: Tab) => {
    longPressedTabIdRef.current = null
    cancelPress()
    if (event.pointerType === 'mouse') {
      return
    }
    const button = event.currentTarget
    const timer = window.setTimeout(() => {
      pressRef.current = null
      longPressedTabIdRef.current = tab.id
      openMenu(tab, button)
    }, LONG_PRESS_MS)
    pressRef.current = { x: event.clientX, y: event.clientY, timer }
  }

  const movePress = (event: PointerEvent<HTMLButtonElement>) => {
    const press = pressRef.current
    if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > LONG_PRESS_SLOP) {
      cancelPress()
    }
  }

  // 押している途中で画面から消えたときに、あとからメニューが開かないようにする。
  useEffect(
    () => () => {
      if (pressRef.current) {
        window.clearTimeout(pressRef.current.timer)
      }
    },
    [],
  )

  const requestDelete = (tab: Tab) => {
    if (tab.accountCount > 0) {
      setDialog({
        kind: 'notice',
        message: `「${tab.name}」にはアカウントが登録されているため削除できません。先にアカウントを外してください。`,
      })
    } else if (props.tabs.length <= 1) {
      setDialog({ kind: 'notice', message: '最後のタブは削除できません。' })
    } else {
      setDialog({ kind: 'confirmingDelete', tab })
    }
  }

  // 選択中の印は、スマホ（画面下部）ではバーの上端、PC（画面上部）では下端に付ける。
  const tabClass = (active: boolean) =>
    `shrink-0 border-y-2 border-transparent px-3 text-sm whitespace-nowrap focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
      active
        ? 'border-t-accent font-semibold text-accent md:border-t-transparent md:border-b-accent'
        : 'text-muted hover:text-ink'
    }`

  // タブの切り替えは下までスクロールしたあとでも使うため、タブの行は常に画面に出しておく。
  // スマホでは親指の届く画面下部に固定し（App 側で、その高さぶん下に余白を取る）、PC では画面上部に固定する。
  // 上部に固定する行は、ページ全体の高さを持つ親の直下に置かないと途中で一緒に流れてしまう。
  // TabBar はこの行だけを描き、ダイアログとメニューは最前面に出るので、親の直下に置ける。
  // PC での高さは h-11 で固定する（サイドバーの md:top-15 はこの高さに合わせている）。
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-panel pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] md:sticky md:top-0 md:bottom-auto md:border-t-0 md:border-b md:p-0">
      <div className="mx-auto flex h-12 max-w-6xl items-stretch gap-2 px-4 md:h-11">
        <nav
          ref={navRef}
          aria-label="タブ"
          className="flex min-w-0 flex-1 items-stretch gap-1 overflow-x-auto [scrollbar-width:none]"
        >
          {props.tabs.map((tab) => {
            const active = !props.savedOpen && tab.id === props.selectedTabId
            return (
              <button
                key={tab.id}
                type="button"
                title="右クリックでタブ名の変更・削除"
                onClick={() => {
                  if (longPressedTabIdRef.current === tab.id) {
                    longPressedTabIdRef.current = null
                    return
                  }
                  props.onSelect(tab.id)
                }}
                onContextMenu={(event) => {
                  event.preventDefault()
                  cancelPress()
                  openMenu(tab, event.currentTarget)
                }}
                onPointerDown={(event) => startPress(event, tab)}
                onPointerMove={movePress}
                onPointerUp={cancelPress}
                onPointerCancel={cancelPress}
                onPointerLeave={cancelPress}
                aria-current={active ? 'page' : undefined}
                // 長押しで文字の選択や iOS のリンクメニューが出ないようにする。
                // 選んだタブへ横スクロールで寄せるとき、右端の＋に隠れないよう余白（scroll-mr）を取る。
                className={`scroll-mr-12 select-none [-webkit-touch-callout:none] ${tabClass(active)}`}
              >
                {tab.name}
                <span className="ml-1 text-xs text-muted">{tab.accountCount}</span>
              </button>
            )
          })}
          {/* タブの右に置く。タブが多くて入りきらないときは、横スクロールの右端に貼り付けて常に見せる。 */}
          <button
            type="button"
            onClick={() => setDialog({ kind: 'creating' })}
            aria-label="タブを追加"
            title="タブを追加"
            className="sticky right-0 shrink-0 bg-panel px-3 text-lg leading-none text-accent hover:text-accent-strong focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            ＋
          </button>
        </nav>
        <button
          type="button"
          onClick={props.onOpenSaved}
          aria-current={props.savedOpen ? 'page' : undefined}
          className={`border-l border-l-line pl-3 ${tabClass(props.savedOpen)}`}
        >
          <span aria-hidden="true">★ </span>保存済み
        </button>
      </div>

      {menu && (
        <TabMenu
          tab={menu.tab}
          anchor={menu.anchor}
          onRename={() => {
            setMenu(null)
            setDialog({ kind: 'renaming', tab: menu.tab })
          }}
          onDelete={() => {
            setMenu(null)
            requestDelete(menu.tab)
          }}
          onClose={() => setMenu(null)}
        />
      )}
      {dialog && (
        <TabDialog
          state={dialog}
          onClose={() => setDialog(null)}
          onCreate={props.onCreate}
          onRename={props.onRename}
          onDelete={props.onDelete}
        />
      )}
    </div>
  )
}
