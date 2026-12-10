FROM node:24-alpine AS build

WORKDIR /app

RUN apk add --no-cache gzip && corepack enable && corepack prepare pnpm@9.15.9 --activate

COPY .npmrc package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm build && \
    find dist -type f \( -name '*.js' -o -name '*.css' -o -name '*.svg' \) -exec gzip -9 -k {} + && \
    node scripts/check-bundle.mjs --require-gz

FROM nginx:stable-alpine-slim

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
