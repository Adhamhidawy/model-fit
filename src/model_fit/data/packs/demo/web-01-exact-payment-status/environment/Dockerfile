FROM node:24.23.0-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ git ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/0.13.13/install.sh | sh \
 && echo 'export PATH="$HOME/.local/bin:$PATH"' >> /root/.bashrc \
 && /root/.local/bin/uv python install 3.12 \
 && /root/.local/bin/uv tool install --python 3.12 mini-swe-agent==2.4.6 --with 'litellm[mcp]==1.114.0' --with orjson==3.13.0 --with fastapi==0.168.1 --exclude-newer 2026-12-18T00:00:00Z
ENV PATH="/root/.local/bin:$PATH"
WORKDIR /app
COPY repo/package.json repo/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY repo/ ./
RUN git init -q -b main && git add -A && git -c user.name=dev -c user.email=dev@localhost commit -q -m 'Ledgerly' \
 && rm -rf .git/logs
