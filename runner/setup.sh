#!/bin/bash
# Prepare an ARM64 Ubuntu machine as a self-hosted GitHub Actions runner host. Run once, as root.
# Creates user `ghrunner` (no sudo), gives it rootless Docker (jobs cannot reach the host's Docker or root),
# and downloads the runner into ~ghrunner/actions-runner as a template. Register repos with add-repo.sh.
# The apt list includes the GTK/WebKit/GStreamer libraries needed to build Tauri desktop apps; trim it to taste.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -y -q uidmap slirp4netns fuse-overlayfs dbus-user-session build-essential pkg-config curl git jq unzip zip   libwebkit2gtk-4.1-dev libgtk-3-dev libxdo-dev libayatana-appindicator3-dev librsvg2-dev patchelf libssl-dev file xvfb   gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav >/dev/null
id ghrunner >/dev/null 2>&1 || useradd -m -s /bin/bash ghrunner
chmod 750 /home/ghrunner
id ghrunner; grep ghrunner /etc/subuid
cat > /etc/apparmor.d/usr.bin.rootlesskit <<'P'
abi <abi/4.0>,
include <tunables/global>

/usr/bin/rootlesskit flags=(unconfined) {
  userns,
  include if exists <local/usr.bin.rootlesskit>
}
P
apparmor_parser -r /etc/apparmor.d/usr.bin.rootlesskit
loginctl enable-linger ghrunner
U=$(id -u ghrunner)
systemctl start user@$U
for i in 1 2 3 4 5 6 7 8 9 10; do [ -S /run/user/$U/bus ] && break; sleep 1; done
R="sudo -iu ghrunner env XDG_RUNTIME_DIR=/run/user/$U DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus"
$R dockerd-rootless-setuptool.sh install 2>&1 | tail -4
$R systemctl --user enable docker >/dev/null 2>&1
$R env DOCKER_HOST=unix:///run/user/$U/docker.sock docker info --format 'rootless={{.SecurityOptions}} root={{.DockerRootDir}}'
$R bash -c 'set -e; mkdir -p ~/actions-runner; cd ~/actions-runner; [ -x ./config.sh ] || { curl -fsSL -o r.tgz https://github.com/actions/runner/releases/download/v2.338.2/actions-runner-linux-arm64-2.338.2.tar.gz; echo "670adb2f268fe21dcbb58b3db0e0aa9d5b3bddfe2c651481336e561ff86de945  r.tgz" | sha256sum -c -; tar xzf r.tgz; rm r.tgz; }'
/home/ghrunner/actions-runner/bin/installdependencies.sh >/dev/null 2>&1 && echo deps-ok
printf 'DOCKER_HOST=unix:///run/user/%s/docker.sock\nXDG_RUNTIME_DIR=/run/user/%s\n' $U $U > /home/ghrunner/actions-runner/.env
chown ghrunner:ghrunner /home/ghrunner/actions-runner/.env
sudo -u ghrunner sudo -n true 2>/dev/null && echo "WARNING: ghrunner HAS SUDO" || echo "ghrunner: no sudo (good)"
id -nG ghrunner; df -h / | tail -1
