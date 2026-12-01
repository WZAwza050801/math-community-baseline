# 移动端协作工作区划分

本文只定义 iOS 与 Android 合作者的代码写入边界。具体任务、优先级、验收要求和 GitHub Issue 链接由项目负责人另行安排。

## iOS 工作区

- 平台专属代码：`community-mobile/app/ios/**`
- Mac/iOS 交接与平台记录：`community-mobile/app/MAC_HANDOFF.md`、任务明确指定的 iOS 验收记录
- 平台验收设备：Mac 上的 Xcode、iOS 模拟器及可用的 iPhone

## Android 工作区

- 平台专属代码：`community-mobile/app/android/**`
- Android 平台记录：任务明确指定的 Android 验收记录
- 平台验收设备：Android SDK、模拟器及合作者可用的实体 Android 设备

## Flutter 共用工作区

以下内容同时影响 iOS 和 Android，不按平台拆成两份：

- Dart 实现：`community-mobile/app/lib/**`
- Flutter 自动化测试：`community-mobile/app/test/**`
- Flutter 依赖：`community-mobile/app/pubspec.yaml`、`community-mobile/app/pubspec.lock`
- 共用接口约定：`community-mobile/contracts/**`
- App 共用说明与验收文档：`community-mobile/app/README.md`、`community-mobile/ACCEPTANCE.md`

共用文件按具体任务分配单一写入人。同一时间不要让两个任务分别修改相同的共用文件；如任务需要改动共用代码，Issue 应明确列出文件范围，并在实现后安排 iOS 与 Android 对应的回归验收。

## GitHub 协作边界

- 每个任务使用独立分支和 Pull Request，从负责人指定的仓库基线开始。
- iOS 与 Android 专属目录可以并行开发；涉及共用工作区时，以 Issue 中明确的写入范围和负责人为准。
- 进度、设备与系统版本、实际执行的验收及未完成项写入对应任务或验收记录。一个平台的结果不替代另一个平台的实测记录。
- 本文不预设任务顺序，也不把尚未安排的工作标记为已开始或已完成。
