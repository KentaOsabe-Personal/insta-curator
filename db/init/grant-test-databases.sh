#!/bin/sh
# アプリの MySQL ユーザーが、テスト用 DB（test_ から始まる名前）を作って消せるようにする。
# MySQL のコンテナの初回初期化（/docker-entrypoint-initdb.d）で実行する。CI も同じ db を使う。
# 開発用 DB（MYSQL_DATABASE）の権限は MySQL のイメージが付けるので、ここでは触らない。
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --host=localhost --user=root \
  --execute="GRANT ALL PRIVILEGES ON \`test\\_%\`.* TO '${MYSQL_USER}'@'%';"
