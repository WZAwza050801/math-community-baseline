# 数学社区微信小程序

工程根目录是本文件夹。用微信开发者工具导入 `community-mobile/miniprogram`。当前机器没有开发者工具，也没有 AppID，所以页面可以准备，工具走查还不能做。

阅读页使用 `fixtures/demo.json`，与 `community-mobile/contracts/v1/demo.json` 相同。登录、验证、发表证明、引用质疑、修订、举报、本人风评和申诉调用本机网站接口 `http://127.0.0.1:8000`。没有调用 `wx.login`。

## 测试

使用 Node.js 22。Windows 可在工作区根目录执行 `. .\enter-community-env.ps1`，将当前 PowerShell 会话切换到项目采用的 C 盘共享工具。

在本目录执行：

```shell
node --test test/read_path.test.js test/client_state.test.js test/participate.test.js
```

`participate.test.js` 会自己拉起一个隔离的网站进程，用临时 SQLite 核同一账号、问题 Q-A 和讨论 102 第 3 楼。
