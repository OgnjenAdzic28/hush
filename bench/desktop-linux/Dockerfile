FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 xvfb xauth dbus dbus-x11 at-spi2-core libatk-adaptor libgail-common \
    fonts-dejavu-core fontconfig libxkbcommon-x11-0 libx11-6 libxcb1 \
    abiword gnumeric galculator gnome-clocks gnome-characters gucharmap kwrite \
    focuswriter xournalpp gnome-font-viewer \
    && rm -rf /var/lib/apt/lists/*
COPY hush /usr/local/bin/hush
RUN ldd /usr/local/bin/hush && /usr/local/bin/hush --version
USER ubuntu
ENV HOME=/home/ubuntu LANG=C.UTF-8 GSK_RENDERER=cairo LIBGL_ALWAYS_SOFTWARE=1
