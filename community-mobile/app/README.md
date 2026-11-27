# 数学社区 App


讨论回复展示其引用的公开讨论、楼层及可用摘录；点击可返回原楼。若引用来源已经撤下或不可公开，刷新后显示不可用提示，不显示旧摘录。页面保持打开时的显示以最近一次读取为准；打开原楼时由服务端再次核验。
iOS 与 Android 共用这一套 Flutter 工程。基线为 Flutter 3.50.1、Dart 3.14.0。Windows 可在工作区根目录执行 `. .\enter-community-env.ps1`，令当前 PowerShell 使用 `C:\DevToolchain\Flutter`；旧的 `D:\flutter` 路径暂时保留。Mac 按 `MAC_HANDOFF.md` 安装相同 Flutter 版本。离线夹具打包在 `assets/demo.json`（与 `../contracts/v1/demo.json` 同步）；有网站时首页和讨论会改读 `http://127.0.0.1:8000`（可用 `--dart-define=COMMUNITY_ORIGIN=...` 覆盖）。

```shell
$env:FLUTTER_STORAGE_BASE_URL = "https://storage.flutter-io.cn"
$env:PUB_HOSTED_URL = "https://pub.flutter-io.cn"
flutter pub get --enforce-lockfile
flutter test
flutter run -d windows
```

在 `community-mobile/app` 目录执行。`flutter test` 覆盖阅读路径与隔离联调（同一 `user-a`、证明 intent、引用、举报/申诉、屏蔽、注销）。请求字段在 `lib/community_api.dart`，与小程序共用接口。总回执见 `../ACCEPTANCE.md`。

网站运行时，App 从公开接口读取首页、新闻详情、专题目录和详情、讨论楼层、开放问题档案、来源与搜索。服务器返回撤下或错误时，App 显示当前状态并提供重试，不使用旧夹具覆盖服务端结果。问题事件保留日期精度、作用范围与核验状态；从问题页返回已打开的楼层时复用原页面。

讨论楼层可打开公开 PNG 和 PDF：点击时重新核对楼层与附件，再下载受大小、类型和文件头检查的内容。图片在 App 内预览；Android 的 PDF 交给系统查看器，没有查看器时提示并留在原讨论。公开 PDF 可能被外部查看器保存或分享，此流程不能用于私人附件。Android 临时文件位于应用缓存，查看器返回时尝试删除，异常残留超过 24 小时后在下次启动时清理。离线夹具只包含描述，不含文件；iOS PDF 预览、实体机及真实论坛权限仍待实现或验收，见 `../WINDOWS_WORKLOG_L97.md`。

在本机 `dev/test` 演示服务中，Android 引用回复可通过系统文件选择器添加一张 PNG（不超过 2 MB），无需授予整个存储空间访问权限。图片先暂存，再与回复一起发表；已确认的图片标识随回复草稿按账号、服务和楼层保存。取消选择保留正文，上传结果不确定时可在当前页面使用同一请求重试；若离开时上传结果仍未确认，需重新选择图片。待确认的回复可先查询结果，选择继续编辑时会提示原图片需重新选择。暂存图片 24 小时后不可继续发表。当前只支持引用回复，不支持证明、新问题、PDF 或 iOS 选图；正式环境上传入口关闭，真机与正式存储仍待验。

讨论正文使用 `flutter_math_fork` 0.7.4 排版 `\(行内公式\)` 与 `$$块级公式$$`；点击公式可打开并选择源码，超长或不能识别的表达式保留原文。代码中的分隔符和金额保持字面值，长公式使用各自的横向滚动区域。该组件为 Apache-2.0 许可、纯 Dart/Flutter 依赖，具体版本及依赖由 `pubspec.lock` 固定。它与网页 KaTeX 支持的命令不完全相同；Android 模拟器已走查，iOS 模拟器、真机、VoiceOver 和数学命令兼容性须在 Mac 实测。

举报结果未确认时，App 会在应用专用目录暂存举报说明和请求标识，不保存登录凭据；重新登录原账号并打开同一楼层的举报后，先查询受理结果，再在必要时重试原请求。受理后删除记录；明确注销后尝试清除当前账号、当前服务在本设备的举报记录，无法确认归属的旧版损坏记录保留并提示。清理失败会提示，其他设备需分别处理；网络错误或注销回执无效时不推断注销成功。卸载、清除应用数据或更换设备会丢失该记录。`path_provider` 与 `crypto` 为该功能新增依赖，版本由 `pubspec.lock` 固定。

尚未提交的举报原因和说明也会自动保存为单独的本机草稿，按服务、账号和楼层隔离；重新打开后仍须用户主动提交。可以确认清除草稿；保存失败时会提示并在关闭前再次确认。草稿不包含登录令牌，但未额外加密，也不会同步到其他设备；卸载或清除数据会丢失。结果未确认的举报优先恢复并查询，避免混淆和重复提交。Android 35 模拟器已实测关闭窗口及强制停止后重新登录恢复；完整 Windows 验收见 `../WINDOWS_WORKLOG_L91.md`，iOS 与实体机仍待验。

证明、退回修订和讨论引用回复保存于应用专用目录，按服务和账号隔离，回复额外区分讨论和楼层；切换栏目、返回页面或重启后登录原账号可恢复。发送前须先保存待确认请求标识，恢复时先查结果，再决定是否重试。保存失败会阻止发送并提示，离开前提醒处理未保存内容；切换退回稿前须先提交或确认放弃当前修订。旧版来源不明的草稿需要用户确认归属；损坏记录只能经确认清除。账号注销后会尝试清除该账号在当前服务的证明、修订和回复记录，清理失败会提示。

这些数据均不包含登录令牌，也未额外加密。卸载、清除应用数据、设备损坏、更换设备或写入未完成时断电可能导致本机草稿丢失；本机记录不是备份。Android 模拟器已核验回复返回、证明切换栏目以及强制停止后的恢复；修订重投由自动化测试覆盖，Android 实体机与 iOS 需另行验收。

资料、屏蔽、申诉和通知操作会检查当前账号与服务：换号或切换服务后，旧请求的迟到结果不会更新当前页面或触发旧通知跳转；同一操作进行中禁止重复发送。隔离竞态回归见 `test/private_operation_race_test.dart`，具体回执见 `../WINDOWS_WORKLOG_L79.md`。

打开站内通知时，先确认服务端返回该通知的已读回执，再进入对应讨论楼层；回执不完整或网络失败会提示重试，已读结果不会被更早发出的通知列表覆盖。没有目标或目标无效的通知只标记已读，不跳转。自动化和隔离站结果见 `../WINDOWS_WORKLOG_L90.md`，真实论坛及移动设备仍待验。

登录回执必须包含有效令牌和账号标识；退出回执必须确认已处理且未注销账号。回执不完整时保留当前本机会话并提示结果尚未确认，服务器实际是否处理须重新核对；账号切换后迟到的回执不会替换新会话。当前测试登录仅用于合成数据：令牌只在进程内存，重启需重新登录；系统浏览器授权、平台安全存储和真实身份尚未接入。详见 `../WINDOWS_WORKLOG_L87.md`。

已登录请求收到当前会话失效的 401 后，App 清除内存会话和“我的”私人列表，提示重新登录，并按原账号及服务保留证明、修订和回复草稿；旧请求的迟到 401 不会注销新会话。注销账号时输入密码错误也可能返回 401，不能据此清除已有登录。当前没有刷新令牌接口或自动续期；实体机及真实身份仍待验收。详见 `../WINDOWS_WORKLOG_L88.md`。

读取本机回复草稿时若会话失效，原账号重新登录后会重新读取，失效前迟到的读取结果不会覆盖新内容。待确认回复会先查服务器再决定是否重发；使用本机隔离账号与临时磁盘验证了失效、换号、页面重建和去重，详见 `../WINDOWS_WORKLOG_L89.md`。

讨论每层的“查看作者资料”按钮以及“我的”中的公开资料入口，可读取公开昵称、简介、研究方向、公开等级和已公开主题；主题进入首楼，返回个人页时重新核对。公开页面不会显示邮箱或具体扣分。离线夹具尚未提供公开个人资料。Android 模拟器与自动化回执见 `../WINDOWS_WORKLOG_L83.md`；实体机与 iOS 待验。

本机 Android SDK 已装在 `%LOCALAPPDATA%\Android\Sdk`（cmdline-tools + platform 35/36 + build-tools）。`flutter doctor` 的 Android toolchain 通过后可：

```shell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
flutter build apk --debug --dart-define=COMMUNITY_ORIGIN=http://10.0.2.2:8000
```

以上命令生成的模拟器演示 APK 在 `build/app/outputs/flutter-apk/app-debug.apk`。启动本机网站演示服务后，Android 模拟器通过 `10.0.2.2:8000` 访问电脑。没有指定 `COMMUNITY_ORIGIN` 的构建默认访问 `127.0.0.1:8000`，在 Android 上指设备自身，不会自动连接电脑网站；每次构建的地址以该次命令为准。仍没有 Mac / Xcode，iOS 模拟器与 TestFlight 见 `MAC_HANDOFF.md`。

Android 模拟器通过 `10.0.2.2` 访问宿主机网站：

```powershell
flutter run -d emulator-5554 --dart-define=COMMUNITY_ORIGIN=http://10.0.2.2:8000
```

Android 真机需开启 USB 调试，并使用手机能够访问的电脑局域网地址重新构建，例如 `flutter build apk --debug --dart-define=COMMUNITY_ORIGIN=http://192.168.1.20:8000`。电脑网站还须监听该局域网接口并允许相应连接；默认演示启动器只监听本机回环，不能直接供手机访问。不要把设备专用地址写入源码；实体设备网络尚待验收。

回复和退回修订的提交或状态查询回执必须指向当前主题；回执不一致时保留待确认草稿，提示重试而不报告成功。检查及平台限制见 `../WINDOWS_WORKLOG_L100.md`。

回复或修订结果未确认时，可先核对本人发表，再选择“已核对，继续编辑”：确认风险后保留正文并恢复编辑，不自动发送；再次提交可能重复。Windows 测试及设备限制见 `../WINDOWS_WORKLOG_L101.md`。

若默认 Maven 站点访问超时，可在完成 `flutter pub get --enforce-lockfile` 后使用项目的可选镜像配置。在 `community-mobile/app/android` 执行：

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
./gradlew.bat assembleDebug --init-script gradle-mirrors.init.gradle
```

该命令使用阿里云 Google/Central 镜像及 Flutter 中国镜像，只影响本次 Gradle 调用；各镜像的可用性取决于网络。
