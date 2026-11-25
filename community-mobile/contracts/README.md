# 共用契约

`v1/demo.json` 由网站演示库导出，小程序原样复制到 `miniprogram/fixtures/demo.json`。

重新导出：

```shell
cd community-web
uv run python -m site_app.export_contract
```

导出物不得包含 `PRIVATE-FIXTURE-ONLY`、隐藏帖标题或撤下稿标题。账号口令只属于合成邮箱 `campus.example` / `outside.example`。
