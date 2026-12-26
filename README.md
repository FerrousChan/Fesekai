# Fesekai

Fesekai 是一个非官方的 **Project SEKAI（世界计划 缤纷舞台！feat. 初音未来 / プロセカ）**
活动榜线查询与预测工具 Android App：支持活动榜线、时速 / 日速、预测、追踪曲线与目标提醒，
也附带一些娱乐小工具。个人自用工具，数据来自公开接口。

**下载**：请到 [Releases](https://github.com/FerrousChan/Fesekai/releases) 页面获取 APK。

> **非官方项目**：与 SEGA、Colorful Palette 及 Project SEKAI（プロジェクトセカイ / 世界计划）官方无关。

## 为什么功能这么多？

因为 Fesekai 本质上是把本人的 Minori Bot 搬到手机上：榜线、预测、时速 / 日速、追踪、目标提醒，
以及各类娱乐功能，都来自同一套 Bot 插件；Bot 里的功能是日积月累、按个人需求和一时灵感
一点点加出来的，搬进 App 后自然就一起带过来了。
功能多是为了把常用的东西集中在一个 App 里，按需使用即可。

## 功能

- **榜线**：榜线曲线与表格（名次 / 分数 / 时速 / 预测）、档位切换、往期数据（活动归档）
- **预测**：各档位预测值；本地预测与 MoeSekai 对比（MoeSekai 预测数据仅 CN 区服有）
- **时速 / 日速**：15 分钟时速与 1h / 24h 增量按实际采样跨度计算，数据不足或采样缺口过大时显示「数据不足」
- **单档曲线页**：单档时速曲线（EWMA）/ 预测曲线（本地预测 + MoeSekai）、顶部数字条、全屏
- **追踪**：多档同框对比曲线；差值视图（相对首位）、卡片排序互换、展开 / 收起（含 1h·24h 增量）、长按复制、较首位 `#N`
- **目标提醒**：在单档曲线页给某名次设置「目标分 / 提前通知分差」；抓取后接近或达到目标时发送系统通知
- **抓取**：后台 / 前台定时抓取；抓取区服勾选（CN / JP / EN，多服并行）；蓝奏云检查更新
- **娱乐**：签到、24 点、Memory 翻牌、扭蛋机、应援商店、刮刮乐、兑换码、扫雷、彩票中心（双色球 / 3D）、积分 / 应援 / 羁绊 / 引继码
- **其他**：多语言（简体中文 / 日本語 / English）、时间标注时区、转场动画

## 兼容性

- Android 7.0（API 24）及以上
- APK 包含 `arm64-v8a` 与 `x86_64` 架构（真机通常为 arm64）

## 预装数据

`app/src/main/assets/pjsk_data/` 中附带了一份基础榜线数据（当前仅 CN / EN 的 `cache_*.json`，不包含 JP）。
数据会随时间过期；App 可自动抓取刷新，也可以在「导入数据」里用 bot 发来的 `cache_*.json` 覆盖。
JP 不预装，首次打开后由抓取生成。

## 构建

环境要求：

- Android Studio（AGP 9.1.1 / Gradle 9.3.1）
- 完整 JDK 17 或更高（需要包含 `javac`，例如 Android Studio 自带 JBR 或 JDK 17+）
- Android SDK Platform 37（compileSdk 37 / targetSdk 37）与 Build Tools 36.0.0+
- Python 3.12（Chaquopy 构建依赖，须为 3.12.x）

Python 路径：

- 默认使用 PATH 中的 `python`
- 或设置环境变量 `FE_PYTHON`（例：`set FE_PYTHON=C:\Python312\python.exe`）
- 或加 Gradle 参数：`-PpythonPath=C:\Python312\python.exe`

签名配置：

- 复制 `keystore.properties.example` 为 `keystore.properties`（该文件已被 `.gitignore` 忽略，不会上传），填写自己的 `storeFile` / `storePassword` / `keyAlias` / `keyPassword`
- 也可以用环境变量 `FE_STORE_PASSWORD`、`FE_KEY_PASSWORD`
- 没有签名配置时仍可构建 debug 包
- ⚠ 请妥善保管 keystore；签名密钥不要随意更换，否则已安装的版本无法覆盖升级

命令：

```bash
# Windows
gradlew.bat assembleDebug
gradlew.bat assembleRelease

# Linux / macOS
./gradlew assembleDebug
./gradlew assembleRelease
```

产物：

- debug：`app/build/outputs/apk/debug/app-debug.apk`
- release：`app/build/outputs/apk/release/app-release.apk`（需要正确配置签名）

## 数据来源

- [rk.exmeaning.com](https://rk.exmeaning.com)
- [api.sekai.best](https://api.sekai.best)
- [pjsk.moe](https://pjsk.moe)

## 反馈

- 邮箱：[1271880@qq.com](mailto:1271880@qq.com)
- Issue：[github.com/FerrousChan/Fesekai/issues](https://github.com/FerrousChan/Fesekai/issues)

## 许可证

[MIT License](LICENSE) —— 可自由使用、修改、分发（请保留版权与许可声明）。

## 关于 AI 生成与真人参与

本项目代码、脚本、资源与构建配置主要由 AI 助手生成。
FerrousChan 负责需求与玩法设计、方案取舍、真机测试、验收和发布。
欢迎通过 Issue 反馈使用中发现的问题。
