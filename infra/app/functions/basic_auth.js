// CloudFront Functions（viewer request）の Basic 認証。
// 正しい値は、関連付けた KeyValueStore のキー basic-auth に、「ID:パスワード」を base64 にした文字列で置く。
// 値はコードと Terraform の state に書かず、CLI で入れる（infra/app/README.md）。
// キーが無いとき（値を入れる前）や読めないときは、だれも通さない。
// 通したリクエストからは Authorization ヘッダーを消す。CloudFront は POST などでは Authorization を
// オリジンに渡し、API のオリジン（ALB）へは HTTP で送るので、消さないと ID とパスワードが平文で流れる。
// サイトのアイコンには認証を求めず、404 を返す。iOS の Safari はアイコンを認証なしで自動で探しに来るので、
// 401 を返すと、ページを開いたあとにもう一度ログインを求められる原因になりうる。
// どれも置いていないファイルなので、S3 には送らない。アイコンを置くときは、ここを直す。
// Basic 認証に通って画面（/）を開いたら、署名付きの Cookie を渡し、次からは Cookie だけでも通す。
// iOS は「ホーム画面に追加」のときに Safari の Cookie を Web アプリへコピーするので、パスワードを自動入力できない
// Web アプリでも、ログインした状態で開ける。Cookie も Authorization と同じ理由で、オリジンへ送る前に消す。
import cf from 'cloudfront';
import crypto from 'crypto';

const kvs = cf.kvs();
const SITE_ICON = /^\/(favicon\.ico|apple-touch-icon[a-z0-9-]*\.png)$/;
const COOKIE_NAME = 'insta_curator_auth';
const COOKIE_MAX_AGE = 365 * 24 * 60 * 60; // 秒

function unauthorized() {
  return {
    statusCode: 401,
    statusDescription: 'Unauthorized',
    headers: {
      'www-authenticate': { value: 'Basic realm="insta-curator", charset="UTF-8"' },
    },
  };
}

function notFound() {
  return { statusCode: 404, statusDescription: 'Not Found' };
}

// 鍵は KeyValueStore の値（ID とパスワード）なので、パスワードを変えると、渡した Cookie はすべて無効になる
function sign(expires, key) {
  return crypto.createHmac('sha256', key).update(COOKIE_NAME + ':' + expires).digest('hex');
}

// Cookie の値は「期限（UNIX 時間の秒）.署名」
function isValidCookie(cookie, key) {
  const match = cookie && /^(\d+)\.([0-9a-f]{64})$/.exec(cookie.value);
  if (!match) {
    return false;
  }
  return Number(match[1]) > Date.now() / 1000 && match[2] === sign(match[1], key);
}

// 画面を開き直させて、Cookie を渡す
function issueCookie(key) {
  const expires = String(Math.floor(Date.now() / 1000) + COOKIE_MAX_AGE);
  const cookies = {};
  cookies[COOKIE_NAME] = {
    value: expires + '.' + sign(expires, key),
    attributes: 'Max-Age=' + COOKIE_MAX_AGE + '; Path=/; Secure; HttpOnly; SameSite=Lax',
  };
  return {
    statusCode: 302,
    statusDescription: 'Found',
    headers: {
      location: { value: '/' },
      'cache-control': { value: 'no-store' },
    },
    cookies: cookies,
  };
}

async function handler(event) {
  const request = event.request;
  if (SITE_ICON.test(request.uri)) {
    return notFound();
  }

  const header = request.headers.authorization;
  const cookie = request.cookies[COOKIE_NAME];
  if (!header && !cookie) {
    return unauthorized();
  }

  let expected;
  try {
    expected = await kvs.get('basic-auth');
  } catch (e) {
    return unauthorized();
  }

  if (!expected) {
    return unauthorized();
  }

  if (!isValidCookie(cookie, expected)) {
    if (!header || header.value !== 'Basic ' + expected) {
      return unauthorized();
    }
    if (request.method === 'GET' && request.uri === '/') {
      return issueCookie(expected);
    }
  }
  delete request.headers.authorization;
  delete request.cookies[COOKIE_NAME];
  return request;
}
