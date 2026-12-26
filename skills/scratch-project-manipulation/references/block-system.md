# Block 积木系统 & Input 格式 & Opcode 速查

> 日常构建/修改请优先使用 `sb3kit` 的 `B.*` 构建器与 `sb3`，避免手写易错的底层 JSON。本文件用于排错与扩展。

## Block 对象

```json
{
  "opcode": "event_whenflagclicked",
  "next": "下一块ID",
  "parent": null,
  "inputs": {},
  "fields": {},
  "shadow": false,
  "topLevel": true,
  "x": 40,
  "y": 40
}
```

- `topLevel: true` → 必须 `parent: null`，带数值 `x`/`y`。
- `topLevel: false` → 必须有合法 `parent`，**不带 `x`/`y` 键**。
- 真实的 `scratch.mit.edu` 导出文件中，部分 `procedures_prototype` 影子块会省略 `parent` 键；部分游离变量/列表报告块会以数组形式存放在 `blocks` 中（`[12, name, id, x, y]` 或 `[13, name, id, x, y]`）。

## 积木链 & C 形块

- `A.next == B` 时必须同时满足 `B.parent == A`。
- C 形块（`control_if` / `control_if_else` / `control_repeat` / `control_forever` / `control_repeat_until`）中，`SUBSTACK`/`SUBSTACK2` 首块的 `parent` 指向 C 形块自身。

## Mutation 规范

**自定义积木** (`procedures_prototype` / `procedures_call`)：
```json
"mutation": {
  "tagName": "mutation",
  "children": [],
  "proccode": "myBlock %s %b",
  "argumentids": "[\"arg_0\", \"arg_1\"]",
  "argumentnames": "[\"参数1\", \"开关\"]",
  "argumentdefaults": "[\"\", \"false\"]",
  "warp": "false"
}
```
- `argumentids`、`argumentnames`、`argumentdefaults` 均为 JSON 编码的字符串。
- `warp` 建议用字符串 `"true"` / `"false"`（部分老项目为布尔值）。
- `procedures_definition` 的 `inputs.custom_block` 为 `[1, proto_id]`；`procedures_prototype` 的 `shadow` 为 `true`。

**`control_stop`**：
```json
"mutation": { "tagName": "mutation", "children": [], "hasnext": "false" }
```
- `hasnext` **必须是字符串** `"true"`（仅 `"other scripts in sprite"` / `"other scripts in stage"`）或 `"false"`（`"all"` / `"this script"`），不能是 JSON 布尔值。

## Input 格式详解

`inputs` 值为 `[type, value]` 或 `[3, value, shadow]`：

| type | 含义 |
|------|------|
| 1 | 仅影子块/字面量（shadow） |
| 2 | 无影子块（block chain / boolean condition） |
| 3 | 被报告块覆盖的影子（`[3, reporter_id_or_var_tuple, shadow]`） |

| subtype | 类型 | 示例 |
|---------|------|------|
| 4 | 数字 | `[4, "10"]` |
| 5 | 正数 | `[5, "10"]` |
| 6 | 正整数 | `[6, "5"]` |
| 7 | 整数 | `[7, "5"]` |
| 8 | 角度 | `[8, "90"]` |
| 9 | 颜色 | `[9, "#ff0000"]` |
| 10 | 字符串 | `[10, "Hello!"]` |
| 11 | 广播（**3 元组**） | `[11, "广播名", "广播ID"]` |
| 12 | 变量（**3 元组**） | `[12, "变量名", "变量ID"]` |
| 13 | 列表（**3 元组**） | `[13, "列表名", "列表ID"]` |

**重要纠错**：变量/列表内联在 `inputs` 中时必须是 **3 元组** `[12, name, id]` / `[13, name, id]`，并用 `type=3` 包裹默认影子：
```json
"VALUE": [3, [12, "得分", "v_123"], [10, ""]]
```

### 控制流槽位规则
- `SUBSTACK`、`SUBSTACK2`、`CONDITION` 规范类型为 **`2`**（`[2, block_id]`）。
- 空槽位允许 `[1, null]` 或 `[2, null]`。
- Scratch 3.32.1 桌面版导出有时会出现 `[3, block_id, null]`（`sb3kit` 验证器标为 `WARN`，`fix` 自动规范化为 `2`）。
- 非空 `SUBSTACK`/`CONDITION` 若误写为 `type=1`，Scratch 会**静默不执行**（验证器报 `ERROR`）。

## 常见影子菜单（Shadow Menus）

以下输入槽不写在 `fields` 上，而是指向 `shadow: true` 的菜单子块：

| 宿主 opcode | input 名 | 菜单 opcode | 菜单 field |
|-------------|----------|-------------|------------|
| `looks_switchcostumeto` | `COSTUME` | `looks_costume` | `COSTUME` |
| `looks_switchbackdropto` | `BACKDROP` | `looks_backdrops` | `BACKDROP` |
| `sound_play` / `sound_playuntildone` | `SOUND_MENU` | `sound_sounds_menu` | `SOUND_MENU` |
| `sensing_keypressed` | `KEY_OPTION` | `sensing_keyoptions` | `KEY_OPTION` |
| `sensing_touchingobject` | `TOUCHINGOBJECTMENU` | `sensing_touchingobjectmenu` | `TOUCHINGOBJECTMENU` |
| `control_create_clone_of` | `CLONE_OPTION` | `control_create_clone_of_menu` | `CLONE_OPTION` |
| `motion_goto` / `motion_glideto` | `TO` | `motion_goto_menu` / `motion_glideto_menu` | `TO` |
| `motion_pointtowards` | `TOWARDS` | `motion_pointtowards_menu` | `TOWARDS` |
| `sensing_distanceto` | `DISTANCETOMENU` | `sensing_distancetomenu` | `DISTANCETOMENU` |
| `sensing_of` | `OBJECT` | `sensing_of_object_menu` | `OBJECT` |
| `pen_changePenColorParamBy` / `pen_setPenColorParamTo` | `COLOR_PARAM` | `pen_menu_colorParam` | `colorParam` |
| `music_playDrumForBeats` | `DRUM` | `music_menu_DRUM` | `DRUM` |
| `music_setInstrument` | `INSTRUMENT` | `music_menu_INSTRUMENT` | `INSTRUMENT` |

特殊值映射：`"_edge_"` (`touching`) / `"_myself_"` (`create_clone`) / `"_random_"` (`goto`, `glideto`) / `"_stage_"` (`sensing_of`) / `"_mouse_"` (`touching`, `goto`, `glideto`, `pointtowards`, `distanceto`)

## Opcode 速查

- **事件**: `event_whenflagclicked` `event_whenkeypressed` `event_whenthisspriteclicked` `event_whenstageclicked` `event_whenbackdropswitchesto` `event_whengreaterthan` `event_whenbroadcastreceived` `event_broadcast` `event_broadcastandwait`
- **运动**: `motion_movesteps` `motion_turnright` `motion_turnleft` `motion_goto` `motion_gotoxy` `motion_glideto` `motion_glidesecstoxy` `motion_pointindirection` `motion_pointtowards` `motion_changexby` `motion_setx` `motion_changeyby` `motion_sety` `motion_ifonedgebounce` `motion_setrotationstyle` `motion_xposition` `motion_yposition` `motion_direction`
- **外观**: `looks_sayforsecs` `looks_say` `looks_thinkforsecs` `looks_think` `looks_switchcostumeto` `looks_nextcostume` `looks_switchbackdropto` `looks_switchbackdroptoandwait` `looks_nextbackdrop` `looks_changesizeby` `looks_setsizeto` `looks_changeeffectby` `looks_seteffectto` `looks_cleargraphiceffects` `looks_show` `looks_hide` `looks_gotofrontback` `looks_goforwardbackwardlayers` `looks_costumenumbername` `looks_backdropnumbername` `looks_size`
- **音效**: `sound_play` `sound_playuntildone` `sound_stopallsounds` `sound_changeeffectby` `sound_seteffectto` `sound_cleareffects` `sound_changevolumeby` `sound_setvolumeto` `sound_volume`
- **控制**: `control_wait` `control_repeat` `control_forever` `control_if` `control_if_else` `control_wait_until` `control_repeat_until` `control_stop` `control_start_as_clone` `control_create_clone_of` `control_delete_this_clone`
- **侦测**: `sensing_touchingobject` `sensing_touchingcolor` `sensing_coloristouchingcolor` `sensing_distanceto` `sensing_askandwait` `sensing_answer` `sensing_keypressed` `sensing_mousedown` `sensing_mousex` `sensing_mousey` `sensing_setdragmode` `sensing_loudness` `sensing_timer` `sensing_resettimer` `sensing_of` `sensing_current` `sensing_dayssince2000` `sensing_username`
- **运算**: `operator_add` `operator_subtract` `operator_multiply` `operator_divide` `operator_random` `operator_gt` `operator_lt` `operator_equals` `operator_and` `operator_or` `operator_not` `operator_join` `operator_letter_of` `operator_length` `operator_contains` `operator_mod` `operator_round` `operator_mathop`
- **变量/列表**: `data_variable` `data_setvariableto` `data_changevariableby` `data_showvariable` `data_hidevariable` `data_listcontents` `data_addtolist` `data_deleteoflist` `data_deletealloflist` `data_insertatlist` `data_replaceitemoflist` `data_itemoflist` `data_itemnumoflist` `data_lengthoflist` `data_listcontainsitem` `data_showlist` `data_hidelist`
- **自定义积木**: `procedures_definition` `procedures_prototype` `procedures_call` `argument_reporter_string_number` `argument_reporter_boolean`
- **画笔** (`extensions: ["pen"]`): `pen_clear` `pen_stamp` `pen_penDown` `pen_penUp` `pen_setPenColorToColor` `pen_changePenColorParamBy` `pen_setPenColorParamTo` `pen_changePenSizeBy` `pen_setPenSizeTo`
- **音乐** (`extensions: ["music"]`): `music_playDrumForBeats` `music_menu_DRUM` `music_restForBeats` `music_playNoteForBeats` `music_setInstrument` `music_menu_INSTRUMENT` `music_setTempo` `music_changeTempo` `music_getTempo`
