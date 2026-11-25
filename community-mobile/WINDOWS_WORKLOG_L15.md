# L15 Windows 同库跨端联合验收

日期：2026-11-26。环境：Windows PowerShell、Node.js 22、Flutter 3.50.1、网站 `uv.lock` 的 Python 3.12 环境。数据：本次脚本临时创建的合成 SQLite；只监听动态分配的 `127.0.0.1` 端口。

## 验收目标

让小程序 API helper 与 Flutter `CommunityApi` 在同一临时网站、同一数据库、同一个演示账号下互相读回发表内容，并核对首页热帖、讨论楼层、开放问题和来源使用同一组稳定 ID。

## 可复跑命令

从工作区根目录运行：

```powershell
. .\enter-community-env.ps1
node .\community-mobile\scripts\joint_acceptance.mjs
```

脚本会启动临时网站，等待 `/health/live`；使用小程序共用 `utils/client.js` 登录并提交合成证明；运行 `app/test/joint_acceptance_test.dart`，由 Flutter 客户端读回小程序主题、核对公共阅读对象并幂等重试另一条证明；最后由小程序 helper 再读 Flutter 主题。脚本结束后杀停本次服务并清理专用 SQLite/WAL/SHM 文件。

## 实际结果

- 命令退出码 0，Flutter 联合用例通过。此次动态 loopback origin 为 `http://127.0.0.1:5408`；同一数据库中，小程序写入主题 ID `117`，重复提交返回同一 ID；Flutter 读回后写入主题 ID `118`，幂等重提仍返回同一 ID；小程序随后读回 Flutter 主题。
- 两端登录演示账号 `lin.an@campus.example`，社区 UID 均为 `user-a`。首页前十热帖顺序为 `102, 101, 103, 104, 105, 106, 107, 108, 109, 110`；讨论目标是可见楼层 `102#3`；档案为 `Q-A`；来源 `source-01` 指向 Q-A。
- 小程序和 Flutter 写入关联 Q-A 的待审核证明后，Q-A 总体状态仍是 `pending_verification`。没有把社区证明或特例活动自动当作原问题已解决。
- 回归：`flutter test --concurrency=1` 为 11 passed、1 skipped；被跳过的是专用联合用例，它由上述脚本在共享服务就绪时单独运行并通过。`flutter analyze` 为 `No issues found!`。完整网站 30 项和小程序实站 21 项的同轮复验见 L13 回执。
- 清理核验未发现 `community-joint-*.sqlite*` 残留；之前运行的演示网站服务仍保持原状态。

## 文件与限制

- 新增 `community-mobile/scripts/joint_acceptance.mjs`，用于建立和清理共享临时后端。
- 新增 `community-mobile/app/test/joint_acceptance_test.dart`，覆盖 Flutter 对小程序写入的读回及反向读回所需的 Flutter 写入。
- 本回执与代码同步至独立 `community-local-baseline` 本地快照，未推送。原工作区和快照的独立关系见根目录 `SESSION_LANES.md`。
- 这是服务端与两端 API helper/客户端的共享数据库验收，不是微信开发者工具编译，也不模拟微信登录、微信分享或真机网络。小程序 GUI 导入/编译仍待开发者工具进入项目编辑窗口后验收；Android 物理真机、Mac/iOS 仍分别待设备和 Mac。
