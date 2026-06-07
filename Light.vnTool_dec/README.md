# Light.vnTool_dec

light.vn解包工具。  
这是一个用于处理解密后 `.dec` 文件的小工具。  
它会根据文件真实内容识别格式，然后复制/移动到分类目录，并改成更合适的扩展名。

集成版还内置 Light.vnTools helper，可先解包 Light.vn 的 `.mcdat` / `.vndat` 原始包，再自动分类解包结果。

## 功能

- 图形界面选择输入目录与输出目录
- 默认递归扫描 `*.dec`
- 默认复制文件，保护原始文件
- 支持 Light.vn 原始包模式：递归查找 `.mcdat` / `.vndat`，解包到输出目录下的 `lightvn_unpacked_时间戳`，再分类
- Light.vn 模式默认会在全部成功后清理临时目录：`lightvn_unpacked_时间戳` 和 `lightvn_archive_copies_时间戳`
- 支持识别常见类型：
  - 音频：flac、mp3、ogg、wav、m4a、wma、ape
  - 图片：png、jpg、gif、webp、bmp、ico、dds、ktx、svg
  - 文本/数据：txt、json、xml、html、ini、yaml、csv、tsv
  - 脚本：py、js、ts、lua、sh、bat、ps1、gd
  - Godot：tscn、tres
  - 压缩包：zip、rar、7z、gz、bz2、xz
  - 文档：pdf、rtf
  - 字体：ttf、otf、woff、woff2
  - 数据库：sqlite
  - 其他未知：bin

## 使用方法

### 方式一：直接运行

1. 安装 Python 3.10 或更新版本
2. 解压本工具包
3. 双击 `run_lightvn_tool_dec.bat`
4. 选择输入类型：
   - `已解密 .dec`：直接分类 `.dec` 文件
   - `Light.vn 原始包`：先处理 `.mcdat` / `.vndat`，再分类
5. 选择文件所在目录
6. 点击“开始分拣”

如果需要排查解包中间文件，可以取消勾选“Light.vn 处理完成后清理临时解包目录”。

输出目录默认是：

```text
输入目录/classified_output
```

处理后会生成：

```text
classified_output/
  audio/
  image/
  text/
  script/
  godot/
  archive/
  document/
  unknown/
  report.csv
```

`report.csv` 会记录每个源文件的识别结果、输出路径、分类、扩展名、识别方式和置信度。

## 打包为 exe

在 Windows 上双击：

```text
build_lightvn_tool_dec.bat
```

它会先从父级 `LightvnTools.csproj` 构建 Light.vnTools helper，再创建独立打包环境 `.build_venv`，安装 PyInstaller，并生成：

```text
dist/Light.vnTool_dec.exe
```

之后可以直接把这个 exe 拿去用。

## Light.vnTools helper

集成版的 Light.vnTools helper 来自本仓库父级 C# 项目：

```text
https://github.com/Manuforest/Light.vnTools
```

许可证为 GNU GPL 3.0。`build_lightvn_tool_dec.bat` 会在打包时生成 `lightvn_helper`，并复制许可证和来源说明。

## 建议工作流

第一次使用时选择“复制到输出目录”。  
确认分类结果没问题后，再考虑使用“移动到输出目录”。  
重点检查 `unknown/` 和 `report.csv`。如果 unknown 很多，说明这批文件可能包含游戏或软件自定义二进制资源，需要进一步分析样本。
