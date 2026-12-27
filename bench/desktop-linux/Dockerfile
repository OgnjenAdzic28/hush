FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    fonts-noto-color-emoji python3-pil python3-opencv python3-numpy \
    python3 xvfb xauth dbus dbus-x11 at-spi2-core libatk-adaptor libgail-common \
    pulseaudio fonts-dejavu-core tesseract-ocr tesseract-ocr-eng fontconfig libxkbcommon-x11-0 libx11-6 libxcb1 \
    abiword gnumeric galculator gnome-clocks gnome-characters gucharmap kwrite \
    focuswriter xournalpp gnome-font-viewer librsvg2-common libgtk-3-bin shared-mime-info \
    $(for p in l3afpad ghostwriter notepadqq kcalc mate-calc mate-system-monitor lxappearance \
       kcharselect kolourpaint gnome-calendar retext scite feathernotes speedcrunch \
       deepin-calculator pencil2d mtpaint openshot-qt shotcut gedit geany formiko kalgebra \
       gnome-system-monitor pavucontrol gimp mypaint calligrasheets kdenlive \
       xpad cherrytree texmaker extcalc font-manager gnome-logs gpick gpaint lazpaint-gtk2 flowblade; do if apt-cache policy "$p" | grep -q '^  Candidate: [0-9]'; then echo "$p"; fi; done) \
    && rm -rf /var/lib/apt/lists/*
COPY optional/ /tmp/optional/
RUN if [ -f /tmp/optional/pinta.deb ]; then dpkg -i /tmp/optional/pinta.deb; fi
COPY hush /usr/local/bin/hush
RUN ldd /usr/local/bin/hush && /usr/local/bin/hush --version
COPY goals.py glyph.py bounds.py one.py view.py tasks.json /
USER ubuntu
ENV HOME=/home/ubuntu OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 LANG=C.UTF-8 GSK_RENDERER=cairo LIBGL_ALWAYS_SOFTWARE=1 \
    XDG_RUNTIME_DIR=/tmp/seat PYTHONDONTWRITEBYTECODE=1 HUSH_SESSION=trial
ENTRYPOINT ["timeout","-k","5","90","xvfb-run","-a","dbus-run-session","--","python3","/one.py"]
