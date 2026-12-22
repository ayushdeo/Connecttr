# Connecttr web app: build the React bundle, serve it with Caddy.
# On the single-box deploy (deploy/) this same Caddy also proxies /api to the API,
# so the browser talks to one origin and cookies stay first-party.
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG REACT_APP_API_BASE=/api
ARG REACT_APP_SITE_URL=
# INLINE_RUNTIME_CHUNK=false: no inline <script>, so the CSP can forbid inline scripts
ENV REACT_APP_API_BASE=$REACT_APP_API_BASE REACT_APP_SITE_URL=$REACT_APP_SITE_URL CI=false GENERATE_SOURCEMAP=false INLINE_RUNTIME_CHUNK=false
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /src/build /srv
COPY Caddyfile.static /etc/caddy/Caddyfile
