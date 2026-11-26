# 共用契约

`v1/demo.json` 由网站演示库导出，并同步到小程序 `miniprogram/fixtures/demo.json` 与 App `app/assets/demo.json`。其中 `sourceDetails` 包含该样例问题及其证据引用的站内来源，供离线演示打开对应来源。

重新导出：

```shell
cd community-web
uv run python -m site_app.export_contract
```

导出物不得包含 `PRIVATE-FIXTURE-ONLY`、隐藏帖标题或撤下稿标题。账号口令只属于合成邮箱 `campus.example` / `outside.example`。

## 投稿结果恢复

已登录用户可以查询自己的主题、回复或退回修订状态：

```text
GET /api/v1/me/submissions/{kind}/{intentId}
kind = topic | reply | revision | report
```

查询使用当前会话身份，不接收用户编号。未找到时返回 `{"found": false}`；找到时只返回提交类型、主题编号、楼层编号、当前状态、版本和提交编号，不返回标题、正文或请求摘要。退回修订按主题当前审核状态返回。客户端只在前次提交结果未知时调用；若未找到，用完全相同的请求内容、版本和 `intentId` 重试。该接口不得缓存。

举报可使用相同接口的 `kind=report` 确认是否已受理。找到时仅返回 `{"found": true, "kind": "report", "reportId": "…"}`；不返回举报说明、被举报对象或站务处理状态。未找到时仍为 `{"found": false}`，查询限定当前举报人且不得缓存。此结果只表示已受理，不代表举报成立或审核已结束。

`GET /api/v1/me/posts` 仅返回当前账号的发布记录，并使用 `Cache-Control: private, no-store`。对 `needs_revision` 的主题，该响应额外包含本人原稿 `sourceMarkdown`，用于预填修订编辑器；其他状态不返回正文。不得将该字段放入公开资料或跨账号响应。

同一响应的 `replies` 项使用 `topicId`、`postNumber`、`topicTitle`、`state` 与 `sourceMarkdown` 字段。客户端以 `topicId/postNumber` 打开原楼，由公开讨论接口重新核对楼层当前状态；不使用列表缓存替代最新权限检查。回复字段仅在当前账号的私有发布响应中提供。

## 问题证据展示

`GET /api/v1/problems/{uid}` 的 `events` 保留原有 `type`、`scope`、`verificationStatus`、`datePrecision`、`statementRef`、`sourceTitle`、`sourceHref` 和 `supersedesId`。响应另外提供展示用的 `typeLabel`、`scopeLabel`、`verificationStatusLabel`、`datePrecisionLabel`、`safeSourceHref` 和 `supersededByIds`；旧客户端可以忽略新增字段。`supersededByIds` 只由同一公开时间线中可见的后续事件计算。`accepted` 显示为“已接纳”，表示事件记录的状态，并不独立证明原题成立；总体状态继续以服务端的 `overallStatus` 为准。

`GET /api/v1/problems` 中每项的 `overallStatus` 与 `overallStatusLabel` 和同一问题详情采用相同的公开证据计算；当核验或撤回后下一次读取列表，不使用导入时残留的旧状态。仅作者声明默认标记 `submitted`，不会自动成为总体核验；特例也不能自动改变原题。发表证据时日期必须符合所选精度并是有效日期，明确适用命题和范围；撤回需指向同一问题的公开事件，变更总体核验须具备单独权限。旧客户端可以忽略新增的列表标签。

总体核验决定使用 `basisEventIds` 记录依据，并在公开响应中提供 `basisState`：`valid` 为依据当前有效，`unavailable` 为至少一条依据不可用，`not_recorded` 为旧记录未保存依据；不可公开的事件编号不会通过该字段泄露。已接纳的总体决定须由具备独立权限的人提交，并引用至少一条同题、总体范围、已接纳且未被更正的 `formal_verification`、`independent_review` 或 `paper_acceptance` 事件。作者声明或特例不能单独作为依据；论文接收事件本身也不会自动改变总体状态。一条决定引用多项依据时须全部有效，不同决定分别计算。旧决定缺少依据时保留历史，状态保守显示待核验，需要重新审查并补录新的决定。

依据指向的站内来源、新闻、问题或讨论楼层不再公开时，该依据不可用；不认识的站内路径不能用作有效依据。外部 HTTP(S) 地址只检查格式，不表示已经实时访问或证实内容；只有标题而无地址的记录仍需人工核验。撤回依据后重新计算总体状态，并向活跃档案编辑发送私有通知。批次导入的撤回事件也保留在后续投影和回退中；无法从仍存数据恢复过去已丢失的历史记录。矛盾证据如何标记与裁决仍待确定。

新闻编辑通过本地接口撤下公开报道、或修改报道使其缺少来源而不可阅读时，如果因此失去最后一项有效总体依据，档案编辑会在同一事务中收到私有提醒；还有其他有效总体决定时不发送降级提醒。旧版本重复请求按版本冲突处理，不重复通知。直接改动数据库或外部系统的内容不经过该通知流程；其他类型来源的状态变化仍需通过其对应业务流程核对。

新闻只有在状态为已发布、来源名称和来源地址均非空时，才出现在首页、新闻列表、详情和搜索中。编辑报道时更新搜索索引；读取已有搜索游标时仍重新检查当前公开状态。来源恢复后可以再次读取和搜索。此规则不验证外部网站的实时可达性。

档案批次切换和回退保留站内编辑事件，且继续应用已记录的问题撤下清单；被撤下问题及其特例不会出现在公开问题、来源和搜索接口，已隐藏事件及依赖它的批次事件也不重新公开。站内事件的编号不与历史批次复用；候选批次若重复使用站内事件编号、更改既有来源编号的目标，或丢失或改写站内事件引用的同题事件、丢失站内来源，事务拒绝切换。历史上仅能依据仍存在的站内写入回执恢复可识别事件，已经丢失的正文不能自动重建；升级会保守应用所有历史批次的撤下记录，撤下后重新公开的审核流程尚待定义。

来源 `href` 原样保留以便核对；只有 `safeSourceHref` / 来源项 `safeHref` 可用于网页链接，未知或不安全地址仅作为文本展示。移动端只把受支持的站内来源和楼层地址转换为站内跳转，其他地址以可复制的文本展示。旧响应缺少展示字段时，移动端按照原字段展示，未知值保留为“未识别”，不得猜测已核验。

`GET /api/v1/sources/{id}` 也提供原始 `href` 和经过安全检查的 `safeHref`。来源表没有单独说明字段时，`note` 为“来源说明未提供。”，不推断资料是否为合成来源；演示夹具整体仍是合成数据。站内自引用地址保留为文本，不作为打开原文的链接。

`GET /api/v1/me/reputation` 的本人风评条目可含 `reviewReason` 与 `reviewedAt`，用于展示申诉复核理由和时间；两者只出现在本人或有权限站务的私有响应中。历史复核没有保存理由的记录保持空值，不推测或补造。

本地演示可在成立的处理决定中设置 `restrictionKind: "posting"` 及可选 `expiresAt`（UTC，格式 `YYYY-MM-DDTHH:mm:ssZ`；省略表示无预设截止时间）。本人和有权限站务的风评条目返回 `restrictionActive`、`restrictionEnforced` 与 `expiresAt`。升级前仅记录的限制标记不会自动生效，`restrictionEnforced: false` 表示本条从未执行限制。各端应显示服务端给出的状态；旧响应缺少 `restrictionActive` 时不推测是否生效。生效时新建讨论、回复与退回稿重交返回 403 `posting_restricted`；之前已经成功的同一请求仍可按原内容和标识重试取回结果。阅读、举报、申诉及新闻线索提交不受此演示限制。每项限制单独判断，复核撤销只解除该项，到期自动结束；正式论坛的权限、范围与处罚政策仍待确认。

## 搜索结果

`GET /api/v1/search` 返回 `items` 与 `nextCursor`。讨论结果的 `id` 是十进制字符串；新闻结果的 `id` 是内部标识，`slug` 才是新闻页面地址的一部分，两者可能不同。客户端用原查询和游标读取下一页，并在结果页重新显示时重新核查公开状态；旧响应缺少新闻 `slug` 时，可从其 `publicUrl` 的新闻路径提取，不能假定 `id` 就是 `slug`。
