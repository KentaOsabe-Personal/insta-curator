# 同じタグでも中身は差し替わるので、SHA-256 で固定する。上げるときは、タグと一緒に書き換える。
FROM node:26.15.1-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33

WORKDIR /app

COPY package*.json ./
RUN npm install

COPY . .

EXPOSE 5173
# 開発用で、公開しない。本番はビルドしたファイルを S3 に置く
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
