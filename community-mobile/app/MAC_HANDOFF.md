# Mac / iOS 交接

本机 Windows 已跑通 Flutter 共用层与 Android API 35 虚拟设备。App 的新闻、专题、讨论、问题和来源阅读路径使用网站公开 API；iOS 模拟器、签名、真机和 TestFlight 仍要在有 Xcode 的 Mac 上验收。

## 要拷过去的目录

1. `community-web/`
2. `community-mobile/app/`
3. `community-mobile/contracts/`

不要依赖这台 Windows 的 `D:\flutter`。在 Mac 上单独安装 Flutter 3.50.1（stable）和 Xcode。

## Mac 上的启动顺序

```shell
# 1. 网站
cd community-web
uv sync
export SITE_ENV=dev
export DEMO_FIXTURES=1
export SESSION_SECRET=dev-only-secret
export PUBLIC_ORIGIN=http://127.0.0.1:8000
uv run uvicorn site_app.main:app --host 127.0.0.1 --port 8000

# 2. App（另开终端）
cd community-mobile/app
export FLUTTER_STORAGE_BASE_URL=https://storage.flutter-io.cn
export PUB_HOSTED_URL=https://pub.flutter-io.cn
flutter pub get
flutter test
flutter run -d ios
```

App 默认请求 `http://127.0.0.1:8000`。模拟器里本机回环可用；真机要把 `lib/main.dart` 里的 origin 改成 Mac 局域网地址，并保证手机和电脑同一网段。

## 先验收什么

1. `flutter test` 全绿（阅读路径、隔离登录/发帖/引用/举报申诉、屏蔽与注销）。
2. `flutter run` 打开新闻 `news-demo-01` → 讨论 102 第 3 楼 → 问题 Q-A → 来源 → 回原楼。
3. 用 `lin.an@campus.example` / `fixture-password` 登录，改资料、看通知、发表证明。
4. 复验新闻、专题、讨论、问题和来源接口路径；从问题页返回已打开的楼层时应回到原页面。
5. iOS 工程签名、模拟器与 TestFlight 按 `community-design/research/iOS首版项目规划书.md` 的 I 线卡片单独记回执。

## 明确缺口

- Android API 35 虚拟设备：Windows 上已安装 debug APK 并通过核心阅读路径；实体设备仍待验收。
- 微信小程序：需要微信开发者工具和 AppID，与 Mac 无关。
- Discourse、真实邮件、商店公开提交：仍要凭据与授权。
