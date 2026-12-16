// CloudFront Functions（viewer request）の Basic 認証。
// 正しい値は、関連付けた KeyValueStore のキー basic-auth に、「ID:パスワード」を base64 にした文字列で置く。
// 値はコードと Terraform の state に書かず、CLI で入れる（infra/app/README.md）。
// キーが無いとき（値を入れる前）や読めないときは、だれも通さない。
// 通したリクエストからは Authorization ヘッダーを消す。CloudFront は POST などでは Authorization を
// オリジンに渡し、API のオリジン（ALB）へは HTTP で送るので、消さないと ID とパスワードが平文で流れる。
// サイトのアイコンには認証を求めず、404 を返す。iOS の Safari はアイコンを認証なしで自動で探しに来るので、
// 401 を返すと、ページを開いたあとにもう一度ログインを求められる原因になりうる。
// どれも置いていないファイルなので、S3 には送らない。アイコンを置くときは、ここを直す。
import cf from 'cloudfront';

const kvs = cf.kvs();
const SITE_ICON = /^\/(favicon\.ico|apple-touch-icon[a-z0-9-]*\.png)$/;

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

async function handler(event) {
  const request = event.request;
  if (SITE_ICON.test(request.uri)) {
    return notFound();
  }

  const header = request.headers.authorization;
  if (!header) {
    return unauthorized();
  }

  let expected;
  try {
    expected = await kvs.get('basic-auth');
  } catch (e) {
    return unauthorized();
  }

  if (!expected || header.value !== 'Basic ' + expected) {
    return unauthorized();
  }
  delete request.headers.authorization;
  return request;
}
