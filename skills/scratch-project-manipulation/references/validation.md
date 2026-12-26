# 验证、排错与自动修复

## 一键校验与修复

```bash
sb3 validate project.sb3 --strict
sb3 fix broken.sb3 -o fixed.sb3 --layout
```

`validate_sb3()` 覆盖 7 层检查：
1. **ZIP 层**：档案可读、`testzip()` 无损坏、`project.json` 存在且为第一个条目（否则 WARN）、UTF-8 JSON 合法。
2. **根结构层**：`targets` 非空、`targets[0].isStage == true`、其余 target `isStage == false`、角色名唯一、`meta.semver == "3.0.0"`、每个 target 至少 1 个造型、`currentCostume` 不越界、`rotationStyle` 合法。
3. **积木图层**：`next`/`parent` 存在且双向一致、`inputs` 子块 `parent` 指向宿主、`topLevel` 与 `parent is None` 一致、无 `next` 环（兼容 `scratch.mit.edu` 在 `procedures_prototype` 上省略 `parent` 键以及数组型游离报告块）。
4. **输入与控制流层**：input type ∈ `{1,2,3}`；非空 `SUBSTACK`/`SUBSTACK2`/`CONDITION` 必须为 `2`（`3` 报 WARN 兼容 Scratch 3.32.1 桌面版导出；`1` 报 ERROR）；内联字面量 subtype ∈ `4..13` 且 `11/12/13` 必须为 3 元组；空槽 `[1, null]`/`[2, null]` 合法。
5. **语义交叉引用层**：变量/列表/广播 ID 存在、`control_stop.mutation.hasnext` 为字符串 `"true"`/`"false"`、`procedures_definition.custom_block` 指向 `procedures_prototype`、`procedures_call` 有匹配 `proccode`、`pen_`/`music_` 等扩展已声明；`--strict` 下检查静态造型/背景/音效名存在。
6. **资源层**：`assetId` 为 32 位小写十六进制 MD5、`md5ext == assetId + "." + dataFormat`、无 `assetUrl` 字段、ZIP 内文件存在且实际 MD5 一致、未引用孤儿文件报 WARN。
7. **监视器层**：`data_variable`/`data_listcontents` 监视器 ID 存在；兼容内置监视器（如 `sensing_timer`、`motion_xposition`）。

> **Python vs CLI**：`validate_sb3(path, strict=True).ok` 在仅有 warning 时仍为 `True`（仅 CLI 在 `--strict` 且存在 warning 时返回退出码 `1`）。Python 调用方若需严格失败，请同时检查 `rep.ok and not rep.warnings`。
>
> **`fix_sb3` 边界**：自动修复不处理错误 MD5、缺失素材文件、`next` 环、未知 opcode、缺失 `proccode` 定义或非法 `meta.semver` / `targets[0].isStage`；默认清理未引用 ZIP 文件（传入 `--keep-orphans` 可保留）。

## 常见症状速查

| 症状 | 原因 | 修复方式 |
|------|------|---------|
| 积木正常显示但完全不执行 | `SUBSTACK`/`CONDITION` 的 type 误为 `1` | `sb3 fix` 或使用 `B.*` |
| 看不到某些积木 | `next`/`parent` 断裂或 `topLevel` 不一致 | `sb3 fix` |
| 积木红色问号/缺失 | opcode 拼错或缺少 `extensions` | `validate` 会直接报错 |
| 白图/无声音 | `md5ext` 缺失或 MD5 不匹配，或音效只放在 Stage | 用 `target.add_sound_preset` 确保音效挂在对应角色 |
| `switch costume to` 静默无效 | 造型名不匹配 | `validate --strict` 会告警 |
| 加载失败/转圈 | `project.json` 不是 ZIP 第一个文件或存在 `assetUrl` | `sb3 fix` |
