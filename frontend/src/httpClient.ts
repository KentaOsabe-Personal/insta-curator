/**
 * エラーの種類。
 * - `backendDown`: バックエンドが動いていない（AWS で止めている、または起動の途中）
 * - `network`: サーバーに接続できなかった（`fetch` 自体の失敗）
 * - `http`: それ以外の、失敗を表すステータスの応答
 */
export type ApiErrorKind = 'backendDown' | 'network' | 'http'

export class ApiError extends Error {
  readonly status: number
  readonly kind: ApiErrorKind

  constructor(message: string, status: number, kind: ApiErrorKind) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.kind = kind
  }
}

/** バックエンドが動いていないときに出す一文。 */
export const BACKEND_DOWN_MESSAGE = 'バックエンドサービスが起動していないため利用できません'
// 起動の途中（ALB や CloudFront がまだ転送できない）に返るステータス。
const BACKEND_STARTING_STATUSES = new Set([502, 503, 504])
// 本文を JSON として読めなかったことを表す。JSON の `null` と区別する。
const NOT_JSON = Symbol('NOT_JSON')

type JsonRequest = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
}

/** Backend の `/api` を呼び、JSON を `unknown` として返す。検証は各 `*Dto.ts` が行う。 */
export async function requestJson(path: string, request: JsonRequest = {}): Promise<unknown> {
  let response: Response
  try {
    response = await fetch(path, {
      method: request.method ?? 'GET',
      headers: request.body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: request.body === undefined ? undefined : JSON.stringify(request.body),
      signal: request.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError('サーバーに接続できませんでした。', 0, 'network')
  }

  if (response.status === 204) {
    return null
  }

  const payload: unknown = await response.json().catch(() => NOT_JSON)
  if (!response.ok) {
    // 止めている間は `/api/*` がフロントの S3 に流れ、JSON ではない（XML の）403 が返る。
    // DRF の 403 は JSON なので、本文を JSON として読めたかで分ける。
    if (
      BACKEND_STARTING_STATUSES.has(response.status) ||
      (response.status === 403 && payload === NOT_JSON)
    ) {
      throw new ApiError(BACKEND_DOWN_MESSAGE, response.status, 'backendDown')
    }
    throw new ApiError(extractErrorMessage(payload, response.status), response.status, 'http')
  }
  return payload === NOT_JSON ? null : payload
}

/** DRF のエラー形式（`{detail}` または `{field: [message]}`）から表示用メッセージを取り出す。 */
export function extractErrorMessage(payload: unknown, status: number): string {
  if (typeof payload === 'object' && payload !== null && !Array.isArray(payload)) {
    const record = payload as Record<string, unknown>
    if (typeof record.detail === 'string') {
      return record.detail
    }
    for (const value of Object.values(record)) {
      if (Array.isArray(value) && typeof value[0] === 'string') {
        return value[0]
      }
      if (typeof value === 'string') {
        return value
      }
    }
  }
  return `リクエストに失敗しました（HTTP ${status}）。`
}

/** バックエンドが動いていない（止めている、または起動の途中）ことを表すエラーか。 */
export function isBackendDownError(error: unknown): boolean {
  return error instanceof ApiError && error.kind === 'backendDown'
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}
