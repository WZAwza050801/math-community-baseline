# 数学社区 App

iOS 与 Android 共用这一套 Flutter 工程。基线为 Flutter 3.50.1、Dart 3.14.0。Windows 可在工作区根目录执行 `. .\enter-community-env.ps1`，令当前 PowerShell 使用 `C:\DevToolchain\Flutter`；旧的 `D:\flutter` 路径暂时保留。Mac 按 `MAC_HANDOFF.md` 安装相同 Flutter 版本。离线夹具打包在 `assets/demo.json`（与 `../contracts/v1/demo.json` 同步）；有网站时首页和讨论会改读 `http://127.0.0.1:8000`（可用 `--dart-define=COMMUNITY_ORIGIN=...` 覆盖）。

```shell
$env:FLUTTER_STORAGE_BASE_URL = "https://storage.flutter-io.cn"
$env:PUB_HOSTED_URL = "https://pub.flutter-io.cn"
flutter pub get --enforce-lockfile
flutter test
flutter run -d windows
```

在 `community-mobile/app` 目录执行。`flutter test` 覆盖阅读路径与隔离联调（同一 `user-a`、证明 intent、引用、举报/申诉、屏蔽、注销）。请求字段在 `lib/community_api.dart`，与小程序共用接口。总回执见 `../ACCEPTANCE.md`。

本机 Android SDK 已装在 `%LOCALAPPDATA%\Android\Sdk`（cmdline-tools + platform 35/36 + build-tools）。`flutter doctor` 的 Android toolchain 通过后可：

```shell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
flutter build apk --debug
```

APK 默认在 `build/app/outputs/flutter-apk/app-debug.apk`。真机需开启 USB 调试，并把 App 请求 origin 改成电脑局域网地址。仍没有 Mac / Xcode，iOS 模拟器与 TestFlight 见 `MAC_HANDOFF.md`。

若默认 Maven 站点访问超时，可在完成 `flutter pub get --enforce-lockfile` 后使用项目的可选镜像配置。在 `community-mobile/app/android` 执行：

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
./gradlew.bat assembleDebug --init-script gradle-mirrors.init.gradle
```

该命令使用阿里云 Google/Central 镜像及 Flutter 中国镜像，只影响本次 Gradle 调用；各镜像的可用性取决于网络。
