# syntax=docker/dockerfile:1.7
# hktvmall-mcp-login: the browser people log in to HKTVmall with (src/hktvmall_login), built on
# mcp-login-base (pinned Google Chrome stable, Xvfb, x11vnc, noVNC, CJK fonts, Mesa/Vulkan,
# browser-node, uv). Adds openssh-client and patchright Chromium (for maintenance).
# Never automates the login (tests/test_login_safety.py).
FROM ghcr.io/benjamin-di/mcp-login-base:sha-5b4f09e8a9cb@sha256:a4c0dfd0ba95a35c3f6676e90460fe8c609bfa89ab543b833829ef6acd2f0060

USER 0

COPY runtime-installer.py /tmp/runtime-installer.py
RUN python /tmp/runtime-installer.py && rm /tmp/runtime-installer.py

ENV HKTVMALL_LOGIN_NOVNC=/opt/novnc

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends openssh-client

# Locked Patchright and its Chromium binary first, so signin-window and other
# Python login dependency updates reuse the cached browser layer.
COPY requirements-patchright.lock /tmp/requirements-patchright.lock
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv pip install --system --compile-bytecode --require-hashes -r /tmp/requirements-patchright.lock \
 && patchright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* /tmp/requirements-patchright.lock

# Remaining locked login dependencies (including signin-window) and managed Chrome policy.
COPY requirements-login.lock /tmp/requirements-login.lock
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv pip install --system --compile-bytecode --require-hashes -r /tmp/requirements-login.lock \
 && python -m signin_window.browser install-policy \
 && rm -f /tmp/requirements-login.lock

WORKDIR /app
COPY pyproject.toml README.md LICENSE hatch_build.py ./
COPY src ./src
COPY scripts/embed-build-identity.py scripts/
ARG VERSION
ARG VCS_REF
RUN python scripts/embed-build-identity.py "$VERSION" "$VCS_REF"
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv pip install --system --compile-bytecode --no-deps . && rm -rf /app/src

RUN python -c "from pathlib import Path; import patchright; p = Path(patchright.__file__).parent / 'driver' / 'node'; p.unlink(missing_ok=True); p.symlink_to('/usr/local/bin/browser-node')" \
 && python -m patchright --version

ARG VERSION=unknown
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
ARG SOURCE_URL=https://github.com/benjamin-di/hktvmall-mcp-server
LABEL org.opencontainers.image.title="hktvmall-mcp-login" \
      org.opencontainers.image.description="The browser people sign in to HKTVmall with, for hktvmall-mcp's connect page" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="${SOURCE_URL}" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}"

EXPOSE 8080
USER 1000:1000
ENTRYPOINT ["dumb-init", "--"]
CMD ["python", "-m", "hktvmall_login"]
