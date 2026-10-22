# Production image: one container serves the API and the built React app (same origin,
# so the session cookie needs no CORS). Used by the deploy instructions in the README.

FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY api/ ./
RUN pip install --no-cache-dir .
COPY --from=web /web/dist /app/static
ENV STATIC_DIR=/app/static \
    UPLOAD_DIR=/data/uploads \
    COOKIE_SECURE=true
EXPOSE 8000
# --proxy-headers: behind the platform's load balancer, take the client IP from
# X-Forwarded-For so login rate limiting is per real client.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
