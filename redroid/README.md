# redroid — Android trong container trên A1 (test app)

- A1: `~/redroid` (compose project `redroid`), Android 15 arm64, 1080x1920, trần 4 GB / 2 CPU.
- Host cần module `binder_linux` (nạp lúc boot qua `/etc/modules-load.d/redroid.conf`).
- ADB: chỉ `127.0.0.1:5555` trên A1 + `tailscale serve --tcp 5555` ⇒ **không có xác thực**, chỉ trong tailnet. Không mở ra Internet.

```
adb connect <your-host>.<tailnet>.ts.net:5555
adb -s <your-host>.<tailnet>.ts.net:5555 install -r app-debug.apk
ANDROID_SERIAL=<your-host>.<tailnet>.ts.net:5555 ./gradlew connectedDebugAndroidTest
scrcpy -s <your-host>.<tailnet>.ts.net:5555        # xem/điều khiển màn hình (brew install scrcpy)
```

- Mở app: `adb shell am start -n <pkg>/<activity>` (`monkey` không chạy trên redroid, mã -5).
- Đổi bản Android: `REDROID_TAG=14.0.0_64only-latest docker compose up -d` (mỗi bản một thư mục `data-<tag>`; có 11–16).
- Xoá sạch dữ liệu máy: `docker compose down && sudo rm -rf data-<tag>`.
- Tắt khi không dùng: `docker compose stop` (~1 GB RAM lúc rảnh).
- Không có Google Play Services (FCM, đăng nhập Google, Billing không chạy); không GPU.
- Thư mục `data-*` không nằm trong backup.
