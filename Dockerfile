# Public demo: the Next.js dashboard and the FastAPI backend in one machine.
# Only the dashboard's port is public; the API listens on localhost.
# Deploy: fly deploy   (see deploy/README.md)

FROM node:22-slim AS dashboard
WORKDIR /app/dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/ ./
RUN npm run build


FROM python:3.12-slim
COPY --from=dashboard /usr/local/bin/node /usr/local/bin/node
WORKDIR /app

COPY backend/pyproject.toml backend/
COPY backend/claims backend/claims
# Editable, so the code finds data/ beside it as it does on a laptop.
RUN pip install --no-cache-dir -e ./backend

COPY data data
COPY --from=dashboard /app/dashboard/.next dashboard/.next
COPY --from=dashboard /app/dashboard/node_modules dashboard/node_modules
COPY dashboard/package.json dashboard/next.config.ts dashboard/
COPY deploy/start.sh deploy/start.sh

ENV PYTHONUNBUFFERED=1 NODE_ENV=production API_URL=http://127.0.0.1:8000
EXPOSE 8080
CMD ["bash", "deploy/start.sh"]
