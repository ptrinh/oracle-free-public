# XFCE desktop + recent xrdp (H.264 x264, FUSE: copy files via clipboard / mount drives) + xorgxrdp. Users: user (uid 1000) + agent (uid 1001).
FROM ubuntu:24.04 AS build
ARG XRDP=0.10.7 XORGXRDP=0.10.5
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl build-essential pkg-config nasm \
    libssl-dev libpam0g-dev libx11-dev libxfixes-dev libxrandr-dev libxkbfile-dev libjpeg-dev libfuse3-dev libx264-dev \
    libopus-dev libpixman-1-dev libimlib2-dev libfreetype-dev xserver-xorg-dev libepoxy-dev libgbm-dev
WORKDIR /src
RUN curl -fsSL https://github.com/neutrinolabs/xrdp/releases/download/v$XRDP/xrdp-$XRDP.tar.gz | tar xz \
 && cd xrdp-$XRDP && ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-fuse --enable-x264 \
      --enable-jpeg --enable-opus --enable-pixman --enable-ipv6 --enable-rfxcodec --enable-painter --with-imlib2 --with-freetype2 \
 && make -j4 && make install && make install DESTDIR=/out
RUN curl -fsSL https://github.com/neutrinolabs/xorgxrdp/releases/download/v$XORGXRDP/xorgxrdp-$XORGXRDP.tar.gz | tar xz \
 && cd xorgxrdp-$XORGXRDP && ./configure --prefix=/usr --sysconfdir=/etc && make -j4 && make install DESTDIR=/out

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive LANG=en_US.UTF-8
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl gnupg sudo locales tzdata dbus dbus-x11 \
    xserver-xorg-core xserver-xorg-input-all xauth x11-xserver-utils xfce4 xfce4-goodies xfce4-terminal \
    libx264-164 libfuse3-3 fuse3 libopus0 libjpeg-turbo8 libpixman-1-0 libimlib2t64 libfreetype6 libpam0g libxkbfile1 openssl \
    librsvg2-common elementary-xfce-icon-theme greybird-gtk-theme gnome-themes-extra fonts-noto-core fonts-noto-cjk fonts-noto-color-emoji fonts-dejavu \
    nano vim git wget unzip htop tmux gh ripgrep xdotool file-roller mousepad ristretto software-properties-common \
 && locale-gen en_US.UTF-8 vi_VN.UTF-8 \
 && install -d -m 0755 /etc/apt/keyrings \
 && curl -fsSL https://packages.mozilla.org/apt/repo-signing-key.gpg -o /etc/apt/keyrings/packages.mozilla.org.asc \
 && echo "deb [signed-by=/etc/apt/keyrings/packages.mozilla.org.asc] https://packages.mozilla.org/apt mozilla main" > /etc/apt/sources.list.d/mozilla.list \
 && printf 'Package: *\nPin: origin packages.mozilla.org\nPin-Priority: 1000\n' > /etc/apt/preferences.d/mozilla \
 && apt-get update && apt-get install -y --no-install-recommends firefox \
 && apt-get purge -y xfce4-screensaver light-locker xscreensaver xscreensaver-data 2>/dev/null; rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor -o /etc/apt/keyrings/google-chrome.gpg \
 && echo "deb [arch=arm64 signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list \
 && apt-get update && apt-get install -y --no-install-recommends google-chrome-stable && rm -rf /var/lib/apt/lists/* /etc/apt/sources.list.d/google-chrome.list.save
COPY --from=build /out/ /
RUN userdel -r ubuntu 2>/dev/null; useradd -m -u 1000 -s /bin/bash -G sudo user \
 && useradd -m -u 1001 -s /bin/bash agent \
 && groupadd -r xrdp && useradd -r -g xrdp -d /run/xrdp -s /usr/sbin/nologin xrdp \
 && echo 'allowed_users=anybody' > /etc/X11/Xwrapper.config \
 && printf '#!/bin/sh\nunset DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR\nexec dbus-launch --exit-with-session startxfce4\n' > /etc/xrdp/startwm.sh && chmod +x /etc/xrdp/startwm.sh \
 && sed -i 's#^certificate=.*#certificate=/etc/desktop/cert.pem#; s#^key_file=.*#key_file=/etc/desktop/key.pem#' /etc/xrdp/xrdp.ini \
 && sed -i -E 's/^fps_num = 60$/fps_num = 24/; s/^threads = 1( |$)/threads = 2\1/' /etc/xrdp/gfx.toml \
 && ldconfig
# cron (daily apt updates; the container has no systemd), ss, automatic security updates, Cloudflare WARP
RUN curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg | gpg --dearmor -o /etc/apt/keyrings/cloudflare-warp.gpg \
 && echo "deb [arch=arm64 signed-by=/etc/apt/keyrings/cloudflare-warp.gpg] https://pkg.cloudflareclient.com/ noble main" > /etc/apt/sources.list.d/cloudflare-client.list \
 && apt-get update && apt-get install -y --no-install-recommends cron iproute2 unattended-upgrades cloudflare-warp freerdp3-x11 xvfb xclip \
 && rm -f /etc/apt/apt.conf.d/docker-disable-periodic-update \
 && printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades \
 && rm -rf /var/lib/apt/lists/*
COPY desk /usr/local/bin/desk
COPY playwright-mcp-desk /usr/local/bin/playwright-mcp-desk
COPY entrypoint.sh /entrypoint.sh
EXPOSE 3389
ENTRYPOINT ["/entrypoint.sh"]
