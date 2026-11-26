# 数学社区微信小程序

工程根目录是本文件夹。用微信开发者工具导入 `community-mobile/miniprogram`。Windows 已安装微信开发者工具 v2.01.2601082；`project.config.json` 当前使用 `touristappid`，可先做本地导入和编译。正式小程序 AppID 与工具首次编译结果仍待确认。

讨论页增加了本地数学公式节点生成：`\(行内\)` 与 `$$块级$$` 使用随工程固定的 KaTeX 和小程序适配器，字体也嵌入工程；不能解析、依赖加载失败或超出预算时保留原文。“复制本楼正文”提供含公式源码的原文。该方案已通过纯逻辑及本机 WXML/WXSS 编译器检查，但尚未在微信开发者工具模拟器或真机验证字体、SVG、长公式布局和复制行为，不能据此声称视觉验收通过。第三方来源和许可记录见 `vendor/math/README.md`。

`fixtures/demo.json` 与 `community-mobile/contracts/v1/demo.json` 相同，可在 `app.js` 将 `useFixture` 设为 `true` 做离线演示。默认使用本机网站接口 `http://127.0.0.1:8000` 读取首页、新闻、专题、讨论楼层、问题、来源和搜索；登录、验证、发表证明、引用质疑、修订、举报、本人风评和申诉也共用这些接口。问题和来源保留稳定 ID 与服务端状态；来源页会返回已打开的对应楼层，冷启动时用目标楼层替换来源页。讨论中的块级公式和代码分别在自身横向滚动容器中展示，正文可换行。没有调用 `wx.login`。

在讨论楼层点击作者名字，或在“我的”中选择“查看我的公开资料”，可以读取公开昵称、简介、研究方向、公开等级及公开主题；主题可进入首楼，返回时会重查公开状态。资料来源是网站的公开用户接口，离线夹具尚未提供此页数据。详情与隔离站验收见 `../WINDOWS_WORKLOG_L82.md`。

“我的”页面分别加载并显示资料、通知、本人主题和回复、风评；单项响应缓慢不会阻止已返回的其他内容显示，失败与空记录分开提示，点击失败提示可重试。任一受保护接口返回登录失效时清除私人内容。页面仍在内存中时，刷新或保存途中修改的资料不会被迟到响应覆盖，换账号时清除上一账号未保存的资料。资料输入没有新增跨页面销毁或重启后的持久化。测试及编译回执见 `../WINDOWS_WORKLOG_L81.md`，微信模拟器和真机显示仍待验。

点击本人通知时，先由网站确认已读，再进入通知对应楼层；网络回执丢失时保留通知并提示重试。连续点击不会重复发起请求，离开页面或切换账号后的旧回执不会触发跳转；目标楼层随后撤下时讨论页重新核查并显示撤下状态。隔离网站回执见 `../WINDOWS_WORKLOG_L84.md`。

举报页面将未提交草稿与已发送但结果未确认的记录分别保存在本机，按服务、账号和楼层隔离；草稿不会自动发送，注销时清理当前账号对应记录。存储失败时保留当前输入并提示，微信缓存可能被清除且未额外加密，不跨设备同步。逻辑测试与限制见 `../WINDOWS_WORKLOG_L92.md`，微信模拟器和真机尚待验。

举报页读取账号或草稿失败时，可在页面选择“重试读取本机记录”。读取恢复前暂停编辑和提交；若提交回执到达时账号记录不可读，仍保留待确认状态，恢复后先查回执。验证见 `../WINDOWS_WORKLOG_L93.md`。

Node 逻辑测试不等于页面编译或真机走查。网站运行命令见 `community-web/README.md`；开发者工具导入 `community-mobile/miniprogram/` 后仍需单独确认导航、视口、微信授权和真机网络。

## 开发者工具本机预览

小程序默认从 `http://127.0.0.1:8000` 读取网站演示 API。要在开发者工具模拟器查看真实接口数据，在项目根目录的 PowerShell 中启动一份隔离的合成数据网站：

也可在 Windows 双击 `community-web/start-demo.cmd`；若 8000 已被占用，该入口会说明情况，不会停止原服务。其默认数据库是本机保留的合成数据，与下列每次新建临时数据库的命令不同；选择其他端口时小程序不会自动改用该端口。详见网站 README。

```powershell
. .\enter-community-env.ps1
Set-Location .\community-web
$env:SITE_ENV='dev'
$env:DEMO_FIXTURES='1'
$env:COMMUNITY_DB = Join-Path $env:TEMP ("math-community-mini-" + [guid]::NewGuid().ToString("N") + ".sqlite")
uv run --locked uvicorn site_app.main:app --host 127.0.0.1 --port 8000
```

在微信开发者工具中导入本目录并编译；暂时没有正式 AppID 时，保留项目配置里的 `touristappid`。该本机地址只用于开发工具模拟器；真机验收还需可从手机访问的开发机地址，并按微信后台配置合法域名与 HTTPS。

微信开发者工具的 GUI 导入和编译不要求开启 IDE Service Port。使用 `cli.bat` 自动控制或社区 MCP 时需要该端口。2026-11-26 L53 检测到本机服务端口已开启；状态可能改变，以当前工具设置和检查为准。当前开发者工具打开着其他项目，不应为了自动化测试擅自关闭或重启它。

在开发者工具中查看本项目时，打开已有的 `math-community` 项目；如果项目列表没有，选择导入并指定 `D:\数学研究平台开发\community-mobile\miniprogram`，使用当前的游客 AppID。点击“编译”，模拟器底部依次可查看新闻、社区、开放问题、我的。首页应显示合成新闻及热帖；要查看刚修改的服务端功能，需在不影响现有用户的时机重启本地网站服务。数据仅供开发演示，不代表正式上线或真实数学结论。

L53 已为 Codex 配置 WaterTian `wechat-devtools-mcp` 0.9.22，握手、只读状态与项目页面列表通过；本机会话工具列表可能需重新载入才能直接发现它。该工具默认的打开动作可能重启微信开发者工具，因此不要在其他项目运行时执行。当前尚未完成本项目的 IDE 完整编译、模拟器运行日志或自动截图；`wechat_file` 对缺少独立 `.wxss` 的页面标为不完整，本项目采用全局 `app.wxss`，不能仅凭这一标记认定缺陷。详细状态见 `../WINDOWS_WORKLOG_L53.md`。

本机所装 WaterTian 0.9.22 的 `wechat_build(action=compile)` 实际通过开发者工具 CLI 的 `preview` 命令触发，并尝试采集调试日志及重连自动化；它不是独立的离线编译器。使用前应确认目标项目及 IDE 状态，尤其不要影响其他已打开项目。L78 的命令行模板和样式检查不产生完整 IDE 工程编译、模拟器交互或真机回执。

## 测试

使用 Node.js 22。Windows 可在工作区根目录执行 `. .\enter-community-env.ps1`，将当前 PowerShell 会话切换到项目采用的 C 盘共享工具。

在本目录执行：

```shell
node --test
```

Windows 项目根目录可运行以下检查，使用微信开发者工具自带的 `wcc.exe`、`wcsc.exe` 分别检查 WXML 和 WXSS，并检查业务 JavaScript 语法；第二条命令用临时工程验证损坏的模板、样式、脚本以及缺失样式引用会失败。已在 PowerShell 7 和 Windows PowerShell 5.1 验证。

```powershell
. .\enter-community-env.ps1
.\community-mobile\scripts\wechat-local-check.ps1
.\community-mobile\scripts\test-wechat-local-check.ps1
```

测试使用 Node.js 22。测试覆盖共享 ID、撤下/错误状态、公式块、来源返回，以及 `app.json` 路由文件、JSON 配置和 JavaScript 语法检查；这些静态检查不等同于微信开发者工具编译。`participate.test.js`、`read_model.test.js` 会自己拉起隔离网站进程并使用临时 SQLite。可选地设置 `COMMUNITY_LIVE=1` 与 `COMMUNITY_ORIGIN=http://127.0.0.1:8000`，与正在运行的网站核对实时对象。
