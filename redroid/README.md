# redroid — Android in a container on A1 (app testing)

- A1: `~/redroid` (compose project `redroid`), Android 15 arm64, 1080x1920, capped at 4 GB / 2 CPUs.
- The host needs the `binder_linux` module (loaded at boot via `/etc/modules-load.d/redroid.conf`).
- ADB: only `127.0.0.1:5555` on A1 + `tailscale serve --tcp 5555` ⇒ **no authentication**, tailnet only. Do not expose it to the Internet.

```
adb connect <your-host>.<tailnet>.ts.net:5555
adb -s <your-host>.<tailnet>.ts.net:5555 install -r app-debug.apk
ANDROID_SERIAL=<your-host>.<tailnet>.ts.net:5555 ./gradlew connectedDebugAndroidTest
scrcpy -s <your-host>.<tailnet>.ts.net:5555        # view/control the screen (brew install scrcpy)
```

- Launch an app: `adb shell am start -n <pkg>/<activity>` (`monkey` does not work on redroid, exit code -5).
- Switch Android version: `REDROID_TAG=14.0.0_64only-latest docker compose up -d` (one `data-<tag>` folder per version; 11–16 are available).
- Wipe the device data: `docker compose down && sudo rm -rf data-<tag>`.
- Stop it when not in use: `docker compose stop` (~1 GB RAM when idle).
- No Google Play Services (FCM, Google sign-in and Billing do not work); no GPU.
- The `data-*` folders are not included in backups.
