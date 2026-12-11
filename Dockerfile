ARG NGINX_BASE=nginx:stable-alpine-slim
FROM node:24-alpine AS build

WORKDIR /app

RUN apk add --no-cache gzip && corepack enable && corepack prepare pnpm@9.15.9 --activate

COPY .npmrc package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm build && \
    find dist -type f \( -name '*.js' -o -name '*.css' -o -name '*.svg' \) -exec gzip -9 -k {} + && \
    node scripts/check-bundle.mjs --require-gz

FROM ${NGINX_BASE}

RUN nginx -V 2>&1 | grep -q -- '--with-http_gzip_static_module'
ENV NGINX_ENVSUBST_FILTER='^(PROXY_CLIENT_IP|SERVER_NAME|PRIMARY_DOMAIN|SSL_CERT_PATH|SSL_KEY_PATH)$' \
    PROXY_CLIENT_IP='$remote_addr' SERVER_NAME="jumoon.us www.jumoon.us" PRIMARY_DOMAIN=jumoon.us \
    SSL_CERT_PATH=/etc/letsencrypt/live/jumoon.us/fullchain.pem \
    SSL_KEY_PATH=/etc/letsencrypt/live/jumoon.us/privkey.pem
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /opt/jumoon-dist
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80 443
