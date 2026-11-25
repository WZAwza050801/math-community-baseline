# 跨端首版验收回执（L9）

日期：2026-11-25。环境：本机 Windows。身份后端：`local-demo`（非 Discourse）。

## 交付物

| 端 | 目录 | 启动 |
| --- | --- | --- |
| 网站 | `community-web/` | `uv sync` → `uv run uvicorn site_app.main:app --host 127.0.0.1 --port 8000`（`DEMO_FIXTURES=1`） |
| 小程序 | `community-mobile/miniprogram/` | 微信开发者工具导入本目录；接口默认 `http://127.0.0.1:8000` |
| App | `community-mobile/app/` | `flutter test`；`flutter run -d windows` 或 `flutter build apk --debug` |
| 共用夹具 | `community-mobile/contracts/v1/demo.json` | App 打包副本在 `app/assets/demo.json` |

Mac / iOS：见 `app/MAC_HANDOFF.md`。

## 已在隔离环境核过

- 网站：`uv run pytest -q` 29 passed；浏览器阅读路径、登录、资料/通知、赞同、屏蔽/注销、新闻与档案编辑、W08 批次。
- 小程序：`node --test`（含 `participate.test.js`）同一账号 / Q-A / 102#3；页面含赞同入口。未装微信开发者工具，未真机。
- App：`flutter test --concurrency=1` 6 passed；首页可改读 `/api/v1/home`，讨论可改读网站楼层；debug APK：`app/build/app/outputs/flutter-apk/app-debug.apk`。Android SDK 本机已通。无真机 USB 验收记录。

## 明确缺口

- 微信开发者工具：本机 `winget install Tencent.WeixinDevTools` 已下载安装包，但安装被取消（`0x800704c7`，多为 UAC/用户取消）。需本机手动装完，并提供 AppID 后才能工具走查。
- Mac·Xcode·iOS、Discourse 测试论坛、真实邮件、商店提交、公开发布、真机装 APK 联调。

## 2026-11-25 01:15 补充

- `node community-mobile/scripts/cross_check.mjs` 对 `http://127.0.0.1:8000`：热帖序、102#3、Q-A、搜索「数论」与夹具一致。
- App 搜索在有 API 时改读 `/api/v1/search`。widget / 小程序相关测试通过。
