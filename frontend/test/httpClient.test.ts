import { ApiError, requestJson } from '../src/httpClient'

const BACKEND_DOWN_MESSAGE = 'バックエンドサービスが起動していないため利用できません'

function stubFetchResponse(body: string, status: number, contentType: string): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(body, { status, headers: { 'Content-Type': contentType } })),
  )
}

async function captureError(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    if (error instanceof ApiError) {
      return error
    }
    throw error
  }
  throw new Error('エラーになりませんでした')
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('requestJson', () => {
  // テストケース: 止めている間に /api/* がフロントの S3 に流れ、XML の 403 が返る
  // 期待値: 「バックエンドが動いていない」種類のエラーになり、文が決まった一文になる
  it('treats a non-JSON 403 as backend down', async () => {
    stubFetchResponse(
      '<?xml version="1.0" encoding="UTF-8"?><Error><Code>AccessDenied</Code></Error>',
      403,
      'application/xml',
    )

    const error = await captureError(requestJson('/api/status'))

    expect(error.kind).toBe('backendDown')
    expect(error.message).toBe(BACKEND_DOWN_MESSAGE)
  })

  // テストケース: JSON ではない 403（HTML）と、起動の途中に ALB や CloudFront が返す 502 / 503 / 504
  // 期待値: どれも「バックエンドが動いていない」種類のエラーで、文が決まった一文になる
  it.each([
    { status: 403, body: '<html><body>Forbidden</body></html>', contentType: 'text/html' },
    { status: 502, body: '<html><body>502 Bad Gateway</body></html>', contentType: 'text/html' },
    {
      status: 503,
      body: '<html><body>503 Service Unavailable</body></html>',
      contentType: 'text/html',
    },
    { status: 504, body: '', contentType: 'text/html' },
  ])(
    'treats HTTP $status ($contentType) as backend down',
    async ({ status, body, contentType }) => {
      stubFetchResponse(body, status, contentType)

      const error = await captureError(requestJson('/api/tabs'))

      expect(error.kind).toBe('backendDown')
      expect(error.message).toBe(BACKEND_DOWN_MESSAGE)
    },
  )

  // テストケース: DRF が返す JSON の 403 / 400、JSON ではない 404 / 500
  // 期待値: 今までどおり、DRF のメッセージか「リクエストに失敗しました（HTTP n）。」の http 種類のエラー
  it.each([
    {
      status: 403,
      body: '{"detail":"この操作を行う権限がありません。"}',
      contentType: 'application/json',
      message: 'この操作を行う権限がありません。',
    },
    {
      status: 400,
      body: '{"username":["このフィールドは必須です。"]}',
      contentType: 'application/json',
      message: 'このフィールドは必須です。',
    },
    {
      status: 404,
      body: '<html><body>Not Found</body></html>',
      contentType: 'text/html',
      message: 'リクエストに失敗しました（HTTP 404）。',
    },
    {
      status: 500,
      body: '<html><body>Server Error</body></html>',
      contentType: 'text/html',
      message: 'リクエストに失敗しました（HTTP 500）。',
    },
  ])(
    'keeps the usual error for HTTP $status ($contentType)',
    async ({ status, body, contentType, message }) => {
      stubFetchResponse(body, status, contentType)

      const error = await captureError(requestJson('/api/accounts', { method: 'POST', body: {} }))

      expect(error.kind).toBe('http')
      expect(error.status).toBe(status)
      expect(error.message).toBe(message)
    },
  )

  // テストケース: fetch 自体が失敗する（ローカルの compose でつながらないなど）
  // 期待値: 今までどおり「サーバーに接続できませんでした。」の network 種類のエラー
  it('keeps the connection error when fetch itself fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )

    const error = await captureError(requestJson('/api/status'))

    expect(error.kind).toBe('network')
    expect(error.message).toBe('サーバーに接続できませんでした。')
  })

  // テストケース: 成功の応答（JSON）
  // 期待値: 本文の JSON をそのまま返す
  it('returns the JSON payload on success', async () => {
    stubFetchResponse('{"mode":"graph"}', 200, 'application/json')

    await expect(requestJson('/api/status')).resolves.toEqual({ mode: 'graph' })
  })
})
