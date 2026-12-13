# 发布约定

桌面版本与成品命名必须遵守 `docs/versioning.md`。版本唯一来源为
`core/version.py`；使用 `tools/build_desktop.py` 打包，不根据日期或构建次数自动改号，
不覆盖同版本的不同发布文件。桌面、独立汉化与网站分别维护版本。

官网发布或服务器维护前先读 [发布备份约定](docs/publishing-backups.md)，按根目录约定保留必要的一致快照与校验记录。只在用户明确要求时做完整备份。

已按用户要求删除的四个历史测试文件不恢复。缺陷修复使用现有测试或聚焦的新回归，
Qt 测试通过 `tools/run_desktop_tests.py` 逐模块独立进程运行。
