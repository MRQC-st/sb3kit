# 附录：历史外部项目逆向案例

> 说明：`自我介绍.sb3` 为历史外部示例，当前仓库中未保留该文件；其 `1057662-ad663c...` 前缀为非标准导出文件名（标准 `.sb3` 要求 `md5ext == assetId + "." + dataFormat`）。

## 项目概要

文件 `自我介绍.sb3`（25KB）：
- 舞台：默认空白，2 默认背景
- 精灵：1 个（"角色1"），3 个造型（共用同一张 SVG！）
- 积木：2 条积木链（绿旗 + 点击启动）
- 资源：5 个文件（1 舞台背景 svg + 1 精灵 svg + 3 造型 svg）
- 音效：1 个（Pop.wav, 48000Hz, 1123 samples）

## 文件清单

```
1057662-ad663c468438dd7fc79c9008b11388a4.svg    ← 舞台背景
cd21514d0531fdff7cc68aa8f90dcdb6.svg            ← 背景库默认
e26bf53469cafd730ca150e745ceeafc.svg            ← 3 个造型共用同一张图！
83a9787d4cb6f3b7632b4ddfebf74367.wav            ← Pop 音效
project.json
```

> 三个造型共用了同一个 `assetId` 的 SVG，Scratch 允许不同 costume 共用相同图片。
