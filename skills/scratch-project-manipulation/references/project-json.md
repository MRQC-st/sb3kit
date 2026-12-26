# project.json 结构与 Target

## 总体骨架

```json
{
  "targets": [
    { /* 舞台 isStage: true */ },
    { /* 精灵 1 */ },
    { /* 精灵 2 */ }
  ],
  "monitors": [],
  "extensions": ["pen", "music"],
  "meta": {
    "semver": "3.0.0",
    "vm": "11.2.0",
    "agent": "..."
  }
}
```

`targets[0]` **永远是舞台**，`targets[1..]` 是精灵。

## Target 公共字段

```json
{
  "isStage": false,
  "name": "Sprite1",
  "variables": {
    "变量ID": ["变量名", 初始值]
  },
  "lists": {
    "列表ID": ["列表名", [元素1, ...]]
  },
  "broadcasts": {
    "广播ID": "广播名"
  },
  "blocks": {},
  "comments": {
    "注释ID": { "blockId": "...", "x": 0, "y": 0, "width": 200, "height": 200, "minimized": false, "text": "..." }
  },
  "currentCostume": 0,
  "costumes": [],
  "sounds": [],
  "volume": 100,
  "layerOrder": 1
}
```

## 精灵专用字段

```json
{ "visible": true, "x": 0, "y": 0, "size": 100, "direction": 90, "draggable": false, "rotationStyle": "all around" }
```

## 舞台专用字段

```json
{ "tempo": 60, "videoTransparency": 50, "videoState": "on", "textToSpeechLanguage": null }
```
