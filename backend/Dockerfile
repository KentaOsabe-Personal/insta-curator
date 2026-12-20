# base: 本番と開発に共通の部分。mysqlclient のビルドに必要なものを入れる。
# 同じタグでも中身は差し替わるので、SHA-256 で固定する。上げるときは、タグと一緒に書き換える。
FROM python:3.15.3-slim@sha256:0a41d7ddcf80fe0a01c788863258a6694f6dfe0d642560c6600931e5770dc600 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y default-libmysqlclient-dev build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# dev: ローカルの compose で使う（compose.yaml の target）。ruff などの開発用の道具も入れる。
FROM base AS dev

COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY . .

EXPOSE 8000
# 開発用で、公開しない。本番用の prod は app のユーザーで動かす
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# prod: AWS の ECS で動かす本番用のイメージ。ARM（Graviton）向けにビルドする。
# migrate は起動時に実行せず、起動のたびに単発のタスクで実行する（.github/workflows/toggle-app.yml）。
FROM base AS prod

ENV DJANGO_DEBUG=false

# Aurora は TLS の接続しか受けないので、RDS の CA の証明書を入れ、DB の接続で使う（config/settings.py）。
# URL から ADD したファイルは 600 になり、app のユーザーで読めないので 644 にする。
ADD --chmod=644 https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem /etc/ssl/certs/rds-global-bundle.pem
ENV MYSQL_SSL_CA=/etc/ssl/certs/rds-global-bundle.pem

COPY . .

# gunicorn は control server のソケットをホームディレクトリに作るので、ホームを作る。
RUN useradd --system --create-home app
USER app

EXPOSE 8000
# gthread で 1 プロセスに複数のスレッドを持ち、動画の中継（長く続くレスポンス）が
# ほかのリクエストを止めないようにする。抽出の API は 1 回で最大 10 件（1 件 30 秒まで）を
# 同期で抽出するので、ワーカーのタイムアウトはそれより長くする。
# keep-alive は ALB のアイドルタイムアウト（180 秒。infra/app/on_demand.tf）より長くする。短いと、ALB が
# 使い回そうとした接続を gunicorn が先に閉じて、ときどき 502 になる。
CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--worker-class", "gthread", \
     "--workers", "2", \
     "--threads", "8", \
     "--timeout", "360", \
     "--keep-alive", "190", \
     "--access-logfile", "-"]
