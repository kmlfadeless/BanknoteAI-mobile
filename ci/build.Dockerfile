# The Android build: Buildozer and python-for-android on Ubuntu. Used by `make apk` and by GitHub Actions, so a
# local build is the same as the release build.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8
RUN apt-get update -qq && apt-get install -qq -y --no-install-recommends \
        autoconf automake build-essential ccache cmake gettext git libffi-dev libltdl-dev libssl-dev libtool \
        openjdk-17-jdk-headless patch pkg-config python3-pip python3-setuptools python3-venv unzip zip zlib1g-dev \
        ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
# Buildozer installs python-for-android's own packages into this environment (no --user with VIRTUAL_ENV set).
ENV VIRTUAL_ENV=/opt/buildozer PATH=/opt/buildozer/bin:$PATH
RUN python3 -m venv /opt/buildozer && pip install --no-cache-dir buildozer==1.6.0 setuptools==84.2.1
# The SDK, the NDK, Gradle and the compiled recipes live in /cache (a volume locally, the Actions cache in CI).
ENV HOME=/cache/home BUILDOZER_BUILD_DIR=/cache/build BUILDOZER_BIN_DIR=/cache/bin
WORKDIR /app
COPY --chmod=755 ci/build-apk.sh /usr/local/bin/build-apk
ENTRYPOINT ["build-apk"]
