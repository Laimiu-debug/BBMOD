# 新手教程底部广告位

2026 年 12 月 3 日，网站从线上镜像 `bbmod-hub:0.4.8` 升级到 `bbmod-hub:0.4.9`。本次逐文件合入广告改动，保留线上已有的脚本和静态资源版本。正式站已配置 Google 签发的发布商编号和「BBMOD 新手教程底部」自适应展示广告单元。

Google 已通过本站所有权验证并收到审核申请。AdSense 网站列表在 07:40（香港时间）记录的审批状态为「正在准备」，[ads.txt](https://bbmod.com/ads.txt) 状态为「已授权」。该域名的自动广告和自动优化实验均已停用。

## 配置

`BBMOD_ADSENSE_CLIENT` 使用 Google 分配的完整 `ca-pub-` 编号。填写后，根路径 `/ads.txt` 提供 Google 的直接销售商记录，可用于 AdSense 站点验证。

`BBMOD_ADSENSE_GUIDE_SLOT` 使用展示广告单元的数字编号。两项配置有效时，[新手教程](https://bbmod.com/guide/)在正文和返回目录链接之后加载一个自适应横幅。该页逐响应生成脚本 nonce。其他页面沿用站点的常规内容安全策略。[隐私说明](https://bbmod.com/privacy/)提供 Google 广告数据使用说明和偏好设置入口。

## 验收和回退

本地网站回归 243 项，242 项通过、1 项跳过。正式基础镜像构建的候选容器通过 `catalog.test_guide_ads` 和 `catalog.test_visitors`。公网核对了发布商记录、教程正文之后唯一的真实广告单元及其加载脚本。首页、下载页、登录页和隐私说明均未加载广告脚本。正式广告填充与收益待 Google 完成审核后观察。

只切换网站应用容器。上个镜像以及服务器上的 `/opt/bbmod-hub/releases/hub-0.4.9/compose.before.yml` 可用于回退。服务器在同一目录保存构建和验收记录。此版本无数据库迁移。
