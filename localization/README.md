# Pocket Tank 简体中文资源

本移植基于上游 0.4.5，参照 [#33](https://github.com/mediacutlet/pocket-tank/issues/33) 和 [#34](https://github.com/mediacutlet/pocket-tank/pull/34) 的讨论。官方构建和 OTA 接口尚未定稿。这里提供可复用的中文表与实战派单语言构建示例。

## 维护翻译

编辑 UTF-8 文件 `zh_CN.tsv`，保留英文原文中的空格、参数顺序与类型。第二列可以为空，例如不需要翻译的英语冠词。交换鱼的 SWAP 译为“交换”，配色页单独显示“换色”。`zh_CN_home.tsv` 按修饰词与地点分组，是 `common/passport.c` 中水域名称的对照表。

在仓库根目录执行以下命令。

```console
python tools/localize_ui.py --table localization/lang_zh_cn.c
python tools/check_zh.py
python tools/idf_szpi.py build
```

`lang_zh_cn.c` 按英文原文的字节顺序排列，使用 #34 的 `lang_pair_t` 和 `lang_table_t` 类型。用于交流和上游接入，依赖该提案的 `lang.h`。实战派不链接这份完整双语表，避免在应用分区重复存放文案。

## 实战派构建

CMake 调用 `tools/localize_ui.py --emit` 生成单语言编译单元。只对列出的界面文件做完整字符串匹配，未匹配的原文保留。模型词表、存档标识、协议和个人命名保持原值。共享标签由展示层转换。工具不会就地改写原始 C 文件。更新上游后请检查新增的界面文件、格式参数、同词异义及显示缓冲区。

界面使用 Fusion Pixel 8px / 12px 字形。其他字形保留 8px，网络名等动态文字在大字号下原尺寸居中显示。标题和常规文字统一使用 12px 点阵，紧凑标注保留 8px，不对点阵做非整数缩放。原始字库和许可证随仓库保留。按钮在文字过宽时尝试缩小字号。静态宽度检查只覆盖可解析的固定字符串和数字宽度，动态参数、自动换行及实际面板仍需单独验证。
