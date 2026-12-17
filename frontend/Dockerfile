# AA014 frontend - multi-stage build.
# Stage 1: build the React/Vite production bundle.
# Stage 2: serve the static files with nginx and proxy /api and /health to the
#          backend service. The browser only talks to this nginx origin, which
#          matches the existing relative "/api" base URL and avoids CORS.

FROM node:22-alpine AS build

WORKDIR /app

# Install exact dependencies from the lockfile first.
COPY package.json package-lock.json ./
RUN npm ci

# Copy the frontend source and build the production bundle.
COPY . .
RUN npm run build

FROM nginx:1.27-alpine AS runtime

# nginx config: static SPA fallback + reverse proxy to the backend service.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD wget -q --spider http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
