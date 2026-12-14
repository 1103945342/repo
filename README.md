# Fxt 软件源

本仓库只发布 Sileo 索引和网页，安装包保留在各项目的公开 GitHub Releases。上游无需另外写入这里。

## 首次上线

1. 在 GitHub 仓库 Settings → Pages → Build and deployment → Source 选择 **GitHub Actions**。
2. 从 Actions → Sync Sileo repository → Run workflow 选择 `main` 运行；以后推送到 main 会自动运行。未开启 Pages 前首次推送可能在 Read Pages URL 步骤失败，开启后重跑即可。
3. 使用部署任务显示的 Pages 根地址（包含项目子目录）添加到 Sileo。打开首页可一键添加或复制地址。网页列出每个包最新收录的版本，点击可查看原 Release。

## 接入与维护

编辑 `manifest.json`：`name` 为源名称，`repositories` 是受信任的公开仓库 `owner/repo` 列表，`keep` 为每个仓库最多保留的正式版数（1–10）。仅加入可以信任其所有发布者的仓库。每个仓库在最近 50 条发布中按发布时间倒序筛选，忽略草稿、预发布和常见测试标签。每版需同时具备：

- 同一 Package、Version 的 `*_iphoneos-arm64.deb` 和 `*_iphoneos-arm64e.deb` 各一个，分别为 Rootless 和 RootHide；其他类型的附件不收录。
- `SHA256SUMS`，每行格式为 SHA256、两个空格、文件名。包控制字段至少含 Package、Version、Architecture、Description、Section、Maintainer。

GitHub Actions 每小时第 13、43 分钟计划检查，可能有排队延迟。无变化时跳过发布。无需单独配置 PAT。手动运行可强制重建索引，仍可使用按 SHA256 缓存的控制信息。首次同步需要读取全部入选安装包，后续只对缓存未命中的包重新下载并计算摘要；有 GitHub 资产摘要时也会比对。不会执行包内脚本，不保存 deb。

缺包、校验失败、身份冲突或网络异常均会中止本次部署，所有项目继续使用上次已部署的索引。查看 Actions 中失败步骤，修复后重跑。不要删除或替换在用附件，否则原下载链接或校验会失效。请递增包版本再发布。SHA256 用于检测完整性，不代替独立的发布者签名；本源未配置 GPG 签名。对长期无提交的公开仓库，留意 GitHub 的定时工作流停用通知，必要时在 Actions 重新启用。
