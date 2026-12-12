// CloudFront Functions（viewer request）の Basic 認証。
// 正しい値は、関連付けた KeyValueStore のキー basic-auth に、「ID:パスワード」を base64 にした文字列で置く。
// 値はコードと Terraform の state に書かず、CLI で入れる（infra/app/README.md）。
// キーが無いとき（値を入れる前）や読めないときは、だれも通さない。
// 通したリクエストからは Authorization ヘッダーを消す。CloudFront は POST などでは Authorization を
// オリジンに渡し、API のオリジン（ALB）へは HTTP で送るので、消さないと ID とパスワードが平文で流れる。
import cf from 'cloudfront';

const kvs = cf.kvs();

function unauthorized() {
  return {
    statusCode: 401,
    statusDescription: 'Unauthorized',
    headers: {
      'www-authenticate': { value: 'Basic realm="insta-curator", charset="UTF-8"' },
    },
  };
}

async function handler(event) {
  const request = event.request;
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
