# 数学社区微信小程序

工程根目录是本文件夹。用微信开发者工具导入 `community-mobile/miniprogram`。Windows 已安装微信开发者工具 v2.01.2601082；`project.config.json` 当前使用 `touristappid`，可先做本地导入和编译。正式小程序 AppID 与工具首次编译结果仍待确认。

`fixtures/demo.json` 与 `community-mobile/contracts/v1/demo.json` 相同，可在 `app.js` 将 `useFixture` 设为 `true` 做离线演示。默认使用本机网站接口 `http://127.0.0.1:8000` 读取首页、新闻、专题、讨论楼层、问题、来源和搜索；登录、验证、发表证明、引用质疑、修订、举报、本人风评和申诉也共用这些接口。问题和来源保留稳定 ID 与服务端状态；来源页会返回已打开的对应楼层，冷启动时用目标楼层替换来源页。讨论中的块级公式和代码分别在自身横向滚动容器中展示，正文可换行。没有调用 `wx.login`。

Node 逻辑测试不等于页面编译或真机走查。网站运行命令见 `community-web/README.md`；开发者工具导入 `community-mobile/miniprogram/` 后仍需单独确认导航、视口、微信授权和真机网络。

## 开发者工具本机预览

小程序默认从 `http://127.0.0.1:8000` 读取网站演示 API。要在开发者工具模拟器查看真实接口数据，在项目根目录的 PowerShell 中启动一份隔离的合成数据网站：

```powershell
. .\enter-community-env.ps1
Set-Location .\community-web
$env:SITE_ENV='dev'
$env:DEMO_FIXTURES='1'
$env:COMMUNITY_DB = Join-Path $env:TEMP ("math-community-mini-" + [guid]::NewGuid().ToString("N") + ".sqlite")
uv run --locked uvicorn site_app.main:app --host 127.0.0.1 --port 8000
```

在微信开发者工具中导入本目录并编译；暂时没有正式 AppID 时，保留项目配置里的 `touristappid`。该本机地址只用于开发工具模拟器；真机验收还需可从手机访问的开发机地址，并按微信后台配置合法域名与 HTTPS。

微信开发者工具的 GUI 导入和编译不要求开启 IDE Service Port。只有使用 `cli.bat` 自动检查登录状态、导入或预览时才需要在工具的“设置 → 安全设置”里手动打开 Service Port。当前本机查询确认该端口关闭；可直接在 GUI 继续，不需要为手动导入而开启它。

## 测试

使用 Node.js 22。Windows 可在工作区根目录执行 `. .\enter-community-env.ps1`，将当前 PowerShell 会话切换到项目采用的 C 盘共享工具。

在本目录执行：

```shell
node --test
```

测试使用 Node.js 22。测试覆盖共享 ID、撤下/错误状态、公式块、来源返回，以及 `app.json` 路由文件、JSON 配置和 JavaScript 语法检查；这些静态检查不等同于微信开发者工具编译。`participate.test.js`、`read_model.test.js` 会自己拉起隔离网站进程并使用临时 SQLite。可选地设置 `COMMUNITY_LIVE=1` 与 `COMMUNITY_ORIGIN=http://127.0.0.1:8000`，与正在运行的网站核对实时对象。
