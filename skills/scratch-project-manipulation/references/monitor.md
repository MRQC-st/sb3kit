# Monitor（舞台监视器）

控制变量/列表在舞台上的显示方式：

```json
{
  "id": "变量ID",
  "mode": "default",
  "opcode": "data_variable",
  "params": { "VARIABLE": "变量名" },
  "spriteName": "Sprite1",
  "value": "",
  "width": 180, "height": 30,
  "x": 0, "y": 0,
  "visible": true,
  "sliderMin": 0, "sliderMax": 100,
  "isDiscrete": false
}
```

`mode`: `default` / `large` / `slider` / `list`
`spriteName`: `null` = 舞台变量, 精灵名 = 局部变量
列表监视器使用 `opcode: "data_listcontents"`、`params: {"LIST": "列表名"}`、`mode: "list"`。
`sb3kit` 的 `ensure_monitor()` 默认使用 `width=0, height=0, isDiscrete=True`（与 Scratch 3.32.1 桌面版导出一致）。
此外 Scratch 还存在内置监视器（如 `sensing_timer`、`motion_xposition`），不包含在变量/列表字典中。
`monitors` 是可选的；用 `proj.add_var(..., show=True)` 或 `proj.add_list(..., show=True)` 可自动生成并防重叠排列。
