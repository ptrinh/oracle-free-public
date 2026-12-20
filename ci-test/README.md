# Automated tests on an A1 machine (Swift on Linux + Android on redroid)

Install both scripts in `/usr/local/bin`; they work for the CI user (`ghrunner`, see `../runner/`) and for you.

- `swift-test <repo root> [package dir] [swift test arguments…]` — runs `swift test` in the `swift:6.4-noble` container
  (change with `SWIFT_TAG`; limits `SWIFT_CPUS`, `SWIFT_MEM`). The whole repo is mounted.
- `android-itest <app.apk> <test.apk> [am instrument arguments…]` — installs both APKs on redroid at `127.0.0.1:5555`,
  runs the instrumentation, uninstalls them; exits 0 when every test passes. Runners queue with flock (one shared device).
- redroid for CI: see `../redroid/`. Install with `NO_SERVE=1 ./install.sh` so ADB listens on 127.0.0.1 only.
  A 1080x2400 screen (`REDROID_HEIGHT=2400` in `.env`) avoids Compose "not displayed" failures seen at 1920.
- **APKs cannot be built on ARM64 Linux**: the Android SDK ships aapt2 for Linux x86_64 only. Build the APKs on an x86
  runner (GitHub-hosted `ubuntu-24.04`) or a Mac, then hand both APKs to the A1 runner to run the tests.
