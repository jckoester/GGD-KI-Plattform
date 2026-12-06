FROM node:22-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-yaml git && rm -rf /var/lib/apt/lists/*

# Repo-Struktur spiegeln: ROOT in generate_taxonomy.py = /repo
# Skript erwartet /repo/frontend/, /repo/scripts/ und die Taxonomie im Backend
WORKDIR /repo/frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ .
# docs/user/ muss beim Vite-Build erreichbar sein (Alias $docs → /docs/user)
COPY docs/user/ /repo/docs/user/
COPY scripts/ /repo/scripts/
# Quelle der generierten taxonomy.js — Systemdatei im Backend, nicht in config/ (ADR-018)
COPY backend/app/context/taxonomy.yaml /repo/backend/app/context/taxonomy.yaml
# Die Plattformversion — einzige Quelle, `vite.config.js` liest sie (0.13, P4)
COPY backend/VERSION /repo/backend/VERSION

ARG PUBLIC_SCHOOL_NAME=GGD-KI-Plattform
ARG PUBLIC_SCHOOL_LOGO_URL=
ARG PUBLIC_SCHOOL_LOGO_URL_LIGHT=
ARG PUBLIC_SCHOOL_LOGO_URL_DARK=
ARG PUBLIC_STUDENT_GRADES=[5,6,7,8,9,10,11,12]
ARG PUBLIC_PERIODS=[1,2,3,4,5,6,7,8]
ENV PUBLIC_SCHOOL_NAME=$PUBLIC_SCHOOL_NAME
ENV PUBLIC_SCHOOL_LOGO_URL=$PUBLIC_SCHOOL_LOGO_URL
ENV PUBLIC_SCHOOL_LOGO_URL_LIGHT=$PUBLIC_SCHOOL_LOGO_URL_LIGHT
ENV PUBLIC_SCHOOL_LOGO_URL_DARK=$PUBLIC_SCHOOL_LOGO_URL_DARK
ENV PUBLIC_STUDENT_GRADES=$PUBLIC_STUDENT_GRADES
ENV PUBLIC_PERIODS=$PUBLIC_PERIODS

RUN npm run build


FROM node:22-slim

WORKDIR /app

COPY --from=builder /repo/frontend/build ./build
COPY --from=builder /repo/frontend/node_modules ./node_modules
COPY --from=builder /repo/frontend/package.json ./

EXPOSE 3000
ENV NODE_ENV=production
CMD ["node", "build"]
