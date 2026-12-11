import {
  asRecord,
  DtoError,
  readBoolean,
  readNullableString,
  readNumber,
  readString,
} from './dtoGuards'
import { formatDate } from './formatters'
import { requestJson } from './httpClient'

/** アクセストークンの状態。expiresAt が null のトークンは期限がない（または不明）。 */
export type TokenStatus = {
  isValid: boolean
  expiresAt: string | null
}

export type AppStatus = {
  mode: 'graph' | 'fake'
  minFetchIntervalMinutes: number
  mediaLimit: number
  /** デモモード、または確認できなかったときは null。 */
  token: TokenStatus | null
}

const DAY = 24 * 60 * 60 * 1000
// 期限までこの日数以内になったら、トークンの更新を促す。
const TOKEN_WARNING_DAYS = 7

function parseTokenStatus(value: unknown): TokenStatus | null {
  if (value === null || value === undefined) {
    return null
  }
  const record = asRecord(value, 'token')
  return {
    isValid: readBoolean(record, 'isValid'),
    expiresAt: readNullableString(record, 'expiresAt'),
  }
}

export function parseStatus(value: unknown): AppStatus {
  const record = asRecord(value, 'status')
  const mode = readString(record, 'mode')
  if (mode !== 'graph' && mode !== 'fake') {
    throw new DtoError(`mode が不明な値です: ${mode}`)
  }
  return {
    mode,
    minFetchIntervalMinutes: readNumber(record, 'minFetchIntervalMinutes'),
    mediaLimit: readNumber(record, 'mediaLimit'),
    token: parseTokenStatus(record.token),
  }
}

/** トークンが無効・期限切れ・期限間近なら、利用者に見せる警告文を返す。 */
export function describeTokenWarning(
  token: TokenStatus | null,
  now: Date = new Date(),
): string | null {
  if (token === null) {
    return null
  }
  const expiresAt = token.expiresAt === null ? null : new Date(token.expiresAt)
  const remaining =
    expiresAt === null || Number.isNaN(expiresAt.getTime())
      ? null
      : expiresAt.getTime() - now.getTime()
  if (!token.isValid || (remaining !== null && remaining <= 0)) {
    return 'アクセストークンが無効か期限切れです。IG_ACCESS_TOKEN（ローカルは .env、AWS は SSM Parameter Store）を更新してください。'
  }
  if (expiresAt === null || remaining === null || remaining > TOKEN_WARNING_DAYS * DAY) {
    return null
  }
  return `アクセストークンの有効期限が近づいています（${formatDate(expiresAt)} まで、あと${Math.ceil(remaining / DAY)}日）。長期トークンを再発行して、IG_ACCESS_TOKEN（ローカルは .env、AWS は SSM Parameter Store）を更新してください。`
}

export async function getStatus(signal?: AbortSignal): Promise<AppStatus> {
  return parseStatus(await requestJson('/api/status', { signal }))
}
