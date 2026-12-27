# sb3kit

[English](README.md) · **简体中文**

**零依赖 Scratch 3.0（`.sb3`）命令行工具、Python DSL、反编译器、校验/修复器与 AI Agent Skill。**

`sb3kit` 让 AI 编程 Agent（以及开发者/编程老师）无需安装 Rust、Node.js 或 MCP Server，仅凭 **Python 标准库**即可在终端中**创建、查看、反编译、语义对比、手术式修改、深度校验并自动修复** Scratch 3.0 项目。

![sb3kit 生成的贪吃蛇在 Scratch 3.32.1 真机运行效果](examples/snake_preview.png)

*由 `sb3 new snake.sb3 --template snake` 直接生成的贪吃蛇项目，在 Scratch 3.32.1 桌面端实机运行截图。*

## 为什么选择 `sb3kit`？

| 能力 | 手改 `project.json` | `goboscript` | `sb3kit` |
|------|:---:|:---:|:---:|
| 零外部依赖（纯 Python 标准库） | ✅ | ❌（需 Rust） | ✅ |
| 从零生成游戏（模板 / JSON Spec / DSL） | 痛苦 | ✅ | ✅ |
| 反编译已有 `.sb3` 为可读伪代码 | ❌ | 有损（`sb2gs`） | ✅ |
| 两个 `.sb3` 的语义级 `diff` | ❌ | ❌ | ✅ |
| 手术式修改已有 `.sb3`（保留原素材/注释） | 极易改坏 | ❌ | ✅ |
| 纯代码生成 SVG 造型/背景与 WAV 音效 | ❌ | ❌ | ✅ |
| 7 层深度校验 + 安全自动修复 | ❌ | 仅编译期 | ✅ |
| 静态玩法逻辑体检（`sb3 lint`，12 条规则） | ❌ | ❌ | ✅ |
| 可选无头 `scratch-vm` 自动试玩与截图（`sb3 playtest`） | ❌ | ❌ | ✅ |
| 内置开箱即用 AI Agent Skill（`SKILL.md`） | ❌ | ❌ | ✅ |

## 快速上手

### 方式一：安装 `sb3` 命令（推荐）

```bash
pip install -e .
sb3 --help
```

### 方式二：零安装直接运行

```bash
python sb3.py --help
# 或
python -m sb3kit --help
```

### 一条命令生成可玩游戏

```bash
sb3 new snake.sb3 --template snake
sb3 validate snake.sb3 --strict
```

### 通过声明式 JSON Spec 编译游戏

```bash
sb3 build examples/space_shooter_spec.json -o space_shooter.sb3
sb3 validate space_shooter.sb3 --strict
```

### 拆解、对比、校验与修复已有项目

```bash
sb3 inspect game.sb3                # 查看目标、监视器坐标、方向、音效采样率/时长
sb3 decompile game.sb3 --ids        # 反编译为可读伪代码（带积木 ID，方便补丁）
sb3 diff before.sb3 after.sb3       # 语义对比（变量、角色、素材、积木差异）
sb3 validate game.sb3 --strict      # 7 层完整性校验
sb3 lint game.sb3 --strict          # 12 条静态玩法/逻辑体检（零依赖）
sb3 playtest --setup                # 一次性安装可选 Node 无头 VM 运行时
sb3 playtest game.sb3 --seconds 5 --screenshots out/
sb3 fix broken.sb3 -o fixed.sb3 --layout
sb3 assets search ./folder parrot   # 在本地 .sb3 目录检索可复用素材
```

## 内置 7 套可玩模板

| 模板 | 游戏 | 亮点 |
|------|------|------|
| `snake` | 贪吃蛇 | 20px 精确棋盘、方向缓冲防掉头（方向键 + WASD）、步数计数克隆蛇身、红/金苹果、三状态一键重开、5 段合成音效 |
| `flappy` | Flappy Bird | 准备/进行/结束三状态、重力跳跃、随机管道克隆、最高分记录 |
| `catcher` | 接水果 | 移动篮子、水果克隆、速度递增、生命值与结束音效 |
| `whack` | 打地鼠 | 30 秒倒计时、地鼠随机克隆、点击得分与难度递增 |
| `starfish` | 抓海星 | 海底背景、方向键移动、海星克隆防连击刷新、巡逻鲨鱼 |
| `maze` | 迷宫 | 8×6 生成树真迷宫（48 格、7 条死胡同分支）、方向键 + WASD 撞墙回弹、旋转终点星星与干净通关界面 |
| `blank` | 入门 | 晴空舞台 + 小猫起步模板 |

![贪吃蛇在 Scratch 3.32.1 中的游戏结束界面](examples/snake_gameover.png)

## Python DSL 与手术式补丁

```python
from sb3kit import ScratchProject, B

# 从零创建项目（内置 SVG 与 WAV 合成）
proj = ScratchProject.new(backdrop="underwater")
score = proj.add_var("得分", 0, show=True)

fish = proj.add_sprite("小鱼", x=-80, y=0, costume="fish", rotation_style="left-right")
fish.add_sound_preset("coin", "coin")
fish.add_script(
    B.when_flag_clicked(),
    B.forever(
        B.if_(B.key_pressed("right arrow"), B.change_x(6)),
        B.if_(B.key_pressed("left arrow"), B.change_x(-6)),
        B.if_on_edge_bounce(),
    ),
)
proj.save("ocean.sb3", validate=True, auto_layout=True)

# 手术式修改已有 .sb3（完整保留原素材和无关积木）
existing = ScratchProject.load("copy.sb3")
best = existing.add_var("最高分", 0, show=True)
stage_scripts = existing.stage.list_scripts()
existing.stage.append_to_script(
    stage_scripts[0]["id"],
    B.if_(B.gt(B.var("得分"), best), B.set_var(best, B.var("得分"))),
)
existing.save("patched.sb3", validate=True)
```

## 接入 AI Agent Skill

仓库自带 [`skills/scratch-project-manipulation/`](skills/scratch-project-manipulation/SKILL.md)（兼容 Claude Code、Codex、Gemini CLI、Antigravity、OpenClaw 等支持 `SKILL.md` 的 Agent）：

- 将 `skills/scratch-project-manipulation/` 复制到 Agent 的技能目录即可（如 `~/.agents/skills/` 或项目 `.claude/skills/`）。
- 内含 CLI/DSL 速查、Scratch 3.0 积木/输入/影子菜单规范、校验规则以及真机踩坑经验（先改状态再发广播、用 `wait_until` 替代空 `repeat_until`、Windows 输入法按键轮询、素材按角色隔离等）。

## 本地开发与测试

```bash
pip install -e ".[dev]"
python -m pytest tests/test_sb3kit.py -v
```

可选：对本地 `.sb3` 语料库目录跑全量回归：

```bash
SB3KIT_CORPUS_DIR=/path/to/sb3-files python -m pytest tests/test_sb3kit.py -v
```

## 协议

[MIT](LICENSE)
