# 共用契约

`v1/demo.json` 由网站演示库导出，小程序原样复制到 `miniprogram/fixtures/demo.json`。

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
