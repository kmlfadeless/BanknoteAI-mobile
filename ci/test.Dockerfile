# The app's tests on a computer: Kivy with a virtual display (xvfb). Used locally and in CI.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends xvfb xauth libgl1 libegl1 libmtdev1 libgles2 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
WORKDIR /app
ENV KIVY_NO_ARGS=1 KIVY_NO_CONSOLELOG=1 KIVY_GL_BACKEND=sdl2
CMD ["timeout", "600", "xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", "python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
