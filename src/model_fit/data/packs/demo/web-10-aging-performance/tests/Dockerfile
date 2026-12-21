FROM node:24.23.0-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /deps
COPY deps/package.json deps/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . /tests/
RUN chmod +x /tests/*.sh
RUN /tests/verifier_build.sh
WORKDIR /work
