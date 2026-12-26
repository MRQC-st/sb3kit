# 资源文件管理（Costume & Sound）

## 文件结构

```
project.sb3
├── project.json           # 项目逻辑（ZIP 的第一个文件）
├── e26bf53469cafd...svg   # 造型文件（文件名 = assetId + .ext）
└── 83a9787d4cb6f3b...wav  # 音效文件
```

**文件名规则**：`assetId`（MD5 小写十六进制）+ `.` + `dataFormat`。

## Costume 造型

```json
{
  "name": "Sasha-a",
  "bitmapResolution": 1,
  "dataFormat": "svg",
  "assetId": "e26bf53469cafd730ca150e745ceeafc",
  "md5ext": "e26bf53469cafd730ca150e745ceeafc.svg",
  "rotationCenterX": 48.12,
  "rotationCenterY": 132.3
}
```

- `bitmapResolution`: 1=矢量(svg，部分官方文件可省略该字段), 2=位图(png@2x)
- `dataFormat`: `"svg"` 或 `"png"`（音效支持 `"wav"` / `"mp3"`）
- `assetId`: 文件内容的 MD5 小写 32 位十六进制
- 切勿保留 `assetUrl` 字段（仅 Scratch 线上服务器有效，本地加载会异常）

## Sound 音效

```json
{
  "name": "Pop",
  "assetId": "83a9787d4cb6f3b7632b4ddfebf74367",
  "dataFormat": "wav",
  "format": "",
  "rate": 48000,
  "sampleCount": 1123,
  "md5ext": "83a9787d4cb6f3b7632b4ddfebf74367.wav"
}
```

`rate` 和 `sampleCount` 加载时会被 Scratch 忽略并覆盖，可以省略。

## 添加新资源

```python
asset_id = hashlib.md5(new_svg_data).hexdigest()
filename = f"{asset_id}.svg"

with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr(filename, new_svg_data)

new_costume = {
    "name": "my-costume",
    "bitmapResolution": 1,
    "dataFormat": "svg",
    "assetId": asset_id,
    "md5ext": filename,
    "rotationCenterX": 0,
    "rotationCenterY": 0
}
target["costumes"].append(new_costume)
```

## 精灵文件

`.sprite3` 结构与 `.sb3` 完全相同，只是 JSON 文件名为 `sprite.json`。
