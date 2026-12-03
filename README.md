# macOS 远程桌面客户端（开发版）

针对 macOS 10.15 Intel 的 RDP 客户端原型。使用 FreeRDP 原生客户端处理 RDP 会话，提供地址、端口、用户名和全屏入口。密码和服务器证书由 FreeRDP 界面处理，本程序不保存密码。主要解决老mac在应用商店里面已经没有能用的远程桌面连接的问题。
提供基本功能，无需安装，解压即可使用。

## 构建

GitHub Actions 工作流在 Intel macOS 构建机上编译 OpenSSL、FreeRDP 和 Swift 界面，生成 DMG 并上传为构建产物。手动运行 `bash scripts/build.sh` 需要 Xcode、CMake、Git 和网络。构建脚本尚未在 macOS 运行验证，不能保证当前配置可以编译或支持所有 RDP 功能。

## 使用前提和限制

- Windows 必须支持并启用远程桌面，账号须有远程登录权限，网络须可达。
- 这是未经 Apple 开发者签名和公证的开发版。需要实际在 macOS 10.15 检查启动、连接和安全提示；不要关闭系统安全保护。
- 基础 RDP、键盘鼠标、证书和身份认证依赖 FreeRDP，尚未实测。网关、文件重定向、多显示器等功能暂未提供界面或验证。
- 源码依赖 FreeRDP（Apache-2.0）和 OpenSSL（Apache-2.0）；分发时须附带适用许可证和声明。
