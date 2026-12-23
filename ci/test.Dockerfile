# The app on a computer: Kivy with a virtual display (xvfb), the tests and the code checks. Used locally and in CI.
#   uv      Python and uv, no packages (`make lock`)
#   test    the default: the locked packages; the app itself is mounted at /app
FROM ghcr.io/astral-sh/uv:0.13.16 AS uv-binary

FROM python:3.13-slim AS uv
COPY --from=uv-binary /uv /usr/local/bin/uv
# The image's own Python, never a downloaded one. The environment is outside /app, where the app is mounted.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON=/usr/local/bin/python3 UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app

FROM uv AS test
RUN apt-get update && apt-get install -y --no-install-recommends xvfb xauth libgl1 libegl1 libmtdev1 libgles2 \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
# --locked: the build fails when uv.lock does not match pyproject.toml.
RUN uv sync --locked --no-cache --compile-bytecode
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp KIVY_NO_ARGS=1 KIVY_NO_CONSOLELOG=1 KIVY_GL_BACKEND=sdl2
CMD ["timeout", "600", "xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", "python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
