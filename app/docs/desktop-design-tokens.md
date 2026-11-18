# 桌面工作台设计令牌

[令牌源文件](../assets/desktop-tokens.json)供 Qt 样式和布局共同读取。尺寸采用逻辑像素，字体以玩家选择的字体和磅数为基准。

视觉隐喻为「战团整备所 · 军需桌」：外层深褐皮革与铁木框，内层羊皮纸账簿；品牌用 Cinzel 与盾徽，主操作与选中态用战旗暗红，焦点与描边用哑铜。

| 用途 | 令牌 | 应用 |
| --- | --- | --- |
| 导航与内容 | `color.sidebar`、`canvas`、`panel` | 侧栏为军需箱皮革与铜边；工作区为羊皮纸账簿与深墨字。字段井用更亮的象牙色。 |
| 材质与图像 | `material`、`size.ruleIcon`、`editorIcon`、`campHeroMin` | 铁灰顶栏、深木表头、战旗暗红和哑铜描边。营地页全幅手绘横幅。装备图位使用百科游戏图标；原版皮革来源见 [素材清单](../assets/game-ui/sources.json)。 |
| 操作与反馈 | `color.primary`、`selection`、`focus`、`danger` | 暗红标识当前导航和主要操作，列表选中用淡赭色，键盘焦点有铜色描边。错误同时显示文字。 |
| 文字 | `typeScale` | 页面标题（品牌族）、分区标题、正文、辅助文字四级。字段名在输入框外。 |
| 距离 | `space` | 4 像素区分字段名和值，8 像素区分关联操作，12–16 像素区分字段和区域，24 像素分隔主要内容。 |
| 交互尺寸 | `size.controlTarget`、`navTarget`、`tableRowMin`、`toolbarMin` | 常用按钮至少 32 像素高，导航和数据行至少 34–36 像素。字号增大时随文字增高。 |
| 条件编辑 | `size.editorWidth`、`requirementsPerPage`、`requirementsCompactPage` | 弹窗参考宽度 500 像素。每页最多四条要求，较矮窗口或较大字号显示两条。 |
| 宽屏布局 | `size.expeditionColumnsWidth`、`detailColumnsWidth` | 空间充足时远征设置与筛选左右排列，详情可与清单并排；较窄时改为上下排列。 |
| 窗口 | `size.windowPreferredWidth`、`windowPreferredHeight` | 初始窗口适配屏幕可用空间。目录和启动操作常驻顶栏，导航按任务分组。 |

## 红装条件

玩家在清单中查看武器、数量与生效门槛，点行内「编辑」直接打开该条。新增和编辑共用一份表单。数量、百分比和分值直接键入。留空表示不限，伤害和穿甲填 0 表示必须带该词条。保存后更新清单，取消和 Esc 丢弃本次输入。

滚轮用于浏览。检查第二条和翻页后的条件时，通过同一可见按钮进入编辑，验证保存、取消、相邻行以及重新打开后的值。用不同字号、紧凑窗口和 Windows 显示缩放检查布局。
