"""Ready-to-play Scratch 3.0 game templates built purely with sb3kit."""

from __future__ import annotations

from . import assets
from .builder import B
from .project import ScratchProject

TEMPLATES = ("blank", "catcher", "flappy", "whack", "starfish", "maze", "snake")


def build_template(name: str = "blank") -> ScratchProject:
    t = name.lower()
    if t == "blank":
        return _blank()
    if t == "catcher":
        return _catcher()
    if t == "flappy":
        return _flappy()
    if t == "whack":
        return _whack()
    if t == "starfish":
        return _starfish()
    if t == "maze":
        return _maze()
    if t == "snake":
        return _snake()
    raise ValueError(f"Unknown template {name!r}. Choose from: {', '.join(TEMPLATES)}")


def _blank() -> ScratchProject:
    p = ScratchProject.new(backdrop="sky")
    cat = p.add_sprite("角色1", x=0, y=0, costume="cat", rotation_style="left-right")
    cat.add_sound_preset("pop", "pop")
    cat.add_script(
        B.when_flag_clicked(),
        B.go_to(0, 0),
        B.start_sound("pop"),
        B.say_for("你好，Scratch！", 2),
    )
    return p


def _catcher() -> ScratchProject:
    """接水果：左右移动篮子接苹果/香蕉，难度递增，生命值与得分。"""
    p = ScratchProject.new(backdrop="sky")
    score = p.add_var("得分", 0, show=True)
    lives = p.add_var("生命", 3, show=True)
    speed = p.add_var("下落速度", 4, show=True)
    state = p.add_var("游戏状态", 1, show=False)  # 1=进行中, 0=已结束
    gameover_bc = "游戏结束"

    p.stage.add_backdrop_preset("gameover", name="gameover", label="游戏结束", subtitle="点击绿旗重新开始")
    p.stage.add_sound_preset("gameover", "gameover")
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("sky"),
        B.set_var(score, 0),
        B.set_var(lives, 3),
        B.set_var(speed, 4),
        B.set_var(state, 1),
        B.forever(
            B.wait(3),
            B.if_(B.and_(B.eq(state, 1), B.lt(speed, 12)), B.change_var(speed, 1)),
        ),
    )
    p.stage.add_script(
        B.when_broadcast(gameover_bc),
        B.set_var(state, 0),
        B.switch_backdrop("gameover"),
        B.play_sound_until_done("gameover"),
        B.stop("all"),
    )

    basket = p.add_sprite("篮子", x=0, y=-132, size=95, rotation_style="don't rotate", costume="basket", costume_color="#C68642", costume_label="")
    basket.add_script(
        B.when_flag_clicked(),
        B.go_to(0, -132),
        B.show(),
        B.forever(
            B.if_(B.or_(B.key_pressed("left arrow"), B.key_pressed("a")), B.change_x(-10)),
            B.if_(B.or_(B.key_pressed("right arrow"), B.key_pressed("d")), B.change_x(10)),
            B.if_on_edge_bounce(),
        ),
    )
    basket.add_script(
        B.when_broadcast(gameover_bc),
        B.hide(),
        B.stop("other scripts in sprite"),
    )

    fruit = p.add_sprite("水果", x=0, y=160, size=75, visible=False, costume="apple")
    fruit.add_costume_preset("banana", name="banana")
    fruit.add_sound_preset("coin", "catch")
    fruit.add_sound_preset("hit", "miss")
    fruit.add_script(
        B.when_flag_clicked(),
        B.hide(),
        B.wait(0.2),
        B.forever(
            B.if_(B.eq(state, 1), B.create_clone("_myself_")),
            B.wait(1.0),
        ),
    )
    fruit.add_script(
        B.when_clone_starts(),
        B.switch_costume(B.random(1, 2)),
        B.go_to(B.random(-200, 200), 170),
        B.show(),
        B.repeat_until(
            B.or_(B.or_(B.touching("篮子"), B.lt(B.y_pos(), -135)), B.neq(state, 1)),
            B.change_y(B.sub(0, speed)),
        ),
        B.if_(
            B.eq(state, 1),
            B.if_else(
                B.touching("篮子"),
                [B.start_sound("catch"), B.change_var(score, 1)],
                [
                    B.start_sound("miss"),
                    B.change_var(lives, -1),
                    B.if_(B.lte(lives, 0), B.set_var(state, 0), B.broadcast(gameover_bc)),
                ],
            ),
        ),
        B.delete_clone(),
    )
    fruit.add_script(
        B.when_broadcast(gameover_bc),
        B.hide(),
        B.stop("other scripts in sprite"),
        B.delete_clone(),
    )
    p.auto_layout()
    return p


def _flappy() -> ScratchProject:
    """Flappy Bird 三种状态：准备(0) / 进行(1) / 结束(2)，重力跳跃，边沿触发防长按，随机管道克隆。"""
    p = ScratchProject.new(backdrop="sky")
    state = p.add_var("状态", 0, show=False)
    score = p.add_var("得分", 0, show=True)
    best = p.add_var("最高分", 0, show=True)
    vy = p.add_var("竖直速度", 0, show=False)

    p.stage.add_backdrop_preset("gameover", name="gameover", label="游戏结束", subtitle="点击绿旗重来")
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("sky"),
        B.set_var(state, 0),
        B.set_var(score, 0),
        B.set_var(vy, 0),
    )
    p.stage.add_script(
        B.when_broadcast("游戏结束"),
        B.set_var(state, 2),
        B.if_(B.gt(score, best), B.set_var(best, score)),
        B.switch_backdrop("gameover"),
    )

    bird = p.add_sprite("小鸟", x=-120, y=0, size=70, costume="bird", rotation_style="don't rotate")
    flap_lock = bird.add_var("空格已按", 0, show=False)
    bird.add_sound_preset("jump", "jump")
    bird.add_sound_preset("hit", "hit")
    bird.add_script(
        B.when_flag_clicked(),
        B.set_var(flap_lock, 0),
        B.go_to(-120, 0),
        B.show(),
        B.say("按空格开始！"),
        B.wait_until(B.key_pressed("space")),
        B.say(""),
        B.set_var(flap_lock, 1),
        B.set_var(state, 1),
        B.set_var(vy, 7.5),
        B.start_sound("jump"),
        B.forever(
            B.if_(
                B.eq(state, 1),
                B.change_var(vy, -0.65),
                B.change_y(vy),
                B.if_else(
                    B.key_pressed("space"),
                    [
                        B.if_(
                            B.eq(flap_lock, 0),
                            B.set_var(flap_lock, 1),
                            B.set_var(vy, 7.5),
                            B.start_sound("jump"),
                        ),
                    ],
                    [B.set_var(flap_lock, 0)],
                ),
                B.if_(
                    B.or_(B.touching("管道"), B.or_(B.gt(B.y_pos(), 165), B.lt(B.y_pos(), -112))),
                    B.start_sound("hit"),
                    B.hide(),
                    B.broadcast("游戏结束"),
                    B.stop("this script"),
                ),
            ),
        ),
    )
    bird.add_script(
        B.when_broadcast("游戏结束"),
        B.say(""),
        B.hide(),
    )

    pipe = p.add_sprite("管道", x=240, y=0, size=100, visible=False, costume="pipe")
    pipe.add_sound_preset("coin", "point")
    pipe.add_script(
        B.when_flag_clicked(),
        B.hide(),
        B.wait_until(B.eq(state, 1)),
        B.forever(
            B.if_(B.eq(state, 1), B.create_clone("_myself_")),
            B.wait(1.8),
        ),
    )
    pipe.add_script(
        B.when_clone_starts(),
        B.go_to(250, B.random(-45, 75)),
        B.show(),
        B.repeat_until(
            B.or_(B.lt(B.x_pos(), -200), B.neq(state, 1)),
            B.change_x(-5),
        ),
        B.if_(
            B.eq(state, 1),
            B.change_var(score, 1),
            B.start_sound("point"),
        ),
        B.delete_clone(),
    )
    pipe.add_script(
        B.when_broadcast("游戏结束"),
        B.hide(),
        B.stop("other scripts in sprite"),
        B.delete_clone(),
    )
    p.auto_layout()
    return p


def _whack() -> ScratchProject:
    """打地鼠：30秒倒计时、地鼠随机克隆出现、点击得分+难度提升。"""
    p = ScratchProject.new(backdrop="grass")
    score = p.add_var("得分", 0, show=True)
    timer_v = p.add_var("剩余时间", 30, show=True)
    interval = p.add_var("出现间隔", 1.2, show=False)

    p.stage.add_backdrop_preset("gameover", name="gameover", label="时间到！", subtitle="看看你的得分")
    p.stage.add_sound_preset("win", "win")
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("grass"),
        B.set_var(score, 0),
        B.set_var(timer_v, 30),
        B.set_var(interval, 1.2),
        B.repeat_until(
            B.lte(timer_v, 0),
            B.wait(1),
            B.change_var(timer_v, -1),
            B.if_(B.gt(interval, 0.45), B.change_var(interval, -0.03)),
        ),
        B.switch_backdrop("gameover"),
        B.broadcast("时间到"),
        B.play_sound_until_done("win"),
        B.stop("all"),
    )

    mole = p.add_sprite("地鼠", x=0, y=0, size=90, visible=False, costume="mole")
    mole.add_sound_preset("pop", "pop")
    mole.add_script(
        B.when_flag_clicked(),
        B.hide(),
        B.wait(0.2),
        B.forever(
            B.create_clone("_myself_"),
            B.wait(interval),
        ),
    )
    mole.add_script(
        B.when_clone_starts(),
        B.go_to(B.random(-180, 180), B.random(-110, 90)),
        B.show(),
        B.wait(B.random(1, 2)),
        B.delete_clone(),
    )
    mole.add_script(
        B.when_clicked(),
        B.start_sound("pop"),
        B.change_var(score, 1),
        B.delete_clone(),
    )
    mole.add_script(
        B.when_broadcast("时间到"),
        B.hide(),
        B.stop("other scripts in sprite"),
        B.delete_clone(),
    )
    p.auto_layout()
    return p


def _starfish() -> ScratchProject:
    """抓海星：海底场景、方向键操控小鱼抓海星、避开鲨鱼、倒计时记分（最低 0 分）。"""
    p = ScratchProject.new(backdrop="underwater")
    score = p.add_var("得分", 0, show=True)
    best = p.add_var("最高分", 0, show=True)
    time_left = p.add_var("倒计时", 30, show=True)

    p.stage.add_backdrop_preset("gameover", name="gameover", label="游戏结束", subtitle="点击绿旗再玩一次")
    p.stage.add_sound_preset("win", "win")
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("underwater"),
        B.set_var(score, 0),
        B.set_var(time_left, 30),
        B.repeat_until(
            B.lte(time_left, 0),
            B.wait(1),
            B.change_var(time_left, -1),
        ),
        B.if_(B.gt(score, best), B.set_var(best, score)),
        B.switch_backdrop("gameover"),
        B.broadcast("游戏结束"),
        B.play_sound_until_done("win"),
        B.stop("all"),
    )

    player = p.add_sprite("小鱼", x=-120, y=0, size=85, costume="fish", rotation_style="left-right")
    player.add_sound_preset("splash", "splash")
    player.add_script(
        B.when_flag_clicked(),
        B.go_to(-120, 0),
        B.set_rotation_style("left-right"),
        B.show(),
        B.start_sound("splash"),
        B.forever(
            B.if_(B.key_pressed("up arrow"), B.change_y(7)),
            B.if_(B.key_pressed("down arrow"), B.change_y(-7)),
            B.if_(B.key_pressed("left arrow"), B.point_in_dir(-90), B.change_x(-7)),
            B.if_(B.key_pressed("right arrow"), B.point_in_dir(90), B.change_x(7)),
            B.if_on_edge_bounce(),
        ),
    )
    player.add_script(
        B.when_broadcast("游戏结束"),
        B.hide(),
        B.stop("other scripts in sprite"),
    )

    starfish = p.add_sprite("海星", x=80, y=50, size=70, visible=False, costume="starfish")
    starfish.add_sound_preset("coin", "coin")
    starfish.add_script(
        B.when_flag_clicked(),
        B.hide(),
        B.wait(0.05),
        B.repeat(4, B.create_clone("_myself_")),
    )
    starfish.add_script(
        B.when_clone_starts(),
        B.go_to(B.random(-200, 200), B.random(-130, 120)),
        B.repeat_until(
            B.gt(B.distance_to("小鱼"), 80),
            B.go_to(B.random(-200, 200), B.random(-130, 120)),
        ),
        B.show(),
        B.forever(
            B.if_(
                B.touching("小鱼"),
                B.start_sound("coin"),
                B.change_var(score, 1),
                B.go_to(B.random(-200, 200), B.random(-130, 120)),
                B.repeat_until(
                    B.gt(B.distance_to("小鱼"), 80),
                    B.go_to(B.random(-200, 200), B.random(-130, 120)),
                ),
            ),
        ),
    )
    starfish.add_script(
        B.when_broadcast("游戏结束"),
        B.hide(),
        B.stop("other scripts in sprite"),
        B.delete_clone(),
    )

    shark = p.add_sprite("鲨鱼", x=160, y=-80, size=80, costume="shark", rotation_style="left-right")
    shark.add_sound_preset("hit", "hit")
    shark.add_script(
        B.when_flag_clicked(),
        B.go_to(160, -80),
        B.point_in_dir(-90),
        B.show(),
        B.forever(
            B.move(4),
            B.if_on_edge_bounce(),
            B.if_(
                B.touching("小鱼"),
                B.start_sound("hit"),
                B.if_(B.gt(score, 0), B.change_var(score, -1)),
                B.wait(0.8),
            ),
        ),
    )
    shark.add_script(
        B.when_broadcast("游戏结束"),
        B.hide(),
        B.stop("other scripts in sprite"),
    )
    p.auto_layout()
    return p


MAZE_COLS = 8
MAZE_ROWS = 6
MAZE_START = (0, 5)
MAZE_GOAL = (7, 0)
# Spanning tree of all 48 cells: 29-cell main path + 7 dead-end branches (47 undirected edges)
MAZE_OPEN_EDGES: tuple[tuple[tuple[int, int], tuple[int, int]], ...] = (
    # Main winding route: (0,5) -> (7,0) (28 edges)
    ((0, 5), (0, 4)), ((0, 4), (0, 3)), ((0, 3), (1, 3)), ((1, 3), (2, 3)),
    ((2, 3), (2, 4)), ((2, 4), (2, 5)), ((2, 5), (3, 5)), ((3, 5), (4, 5)),
    ((4, 5), (4, 4)), ((4, 4), (4, 3)), ((4, 3), (4, 2)), ((4, 2), (3, 2)),
    ((3, 2), (2, 2)), ((2, 2), (1, 2)), ((1, 2), (1, 1)), ((1, 1), (2, 1)),
    ((2, 1), (3, 1)), ((3, 1), (3, 0)), ((3, 0), (4, 0)), ((4, 0), (5, 0)),
    ((5, 0), (5, 1)), ((5, 1), (5, 2)), ((5, 2), (5, 3)), ((5, 3), (6, 3)),
    ((6, 3), (6, 2)), ((6, 2), (6, 1)), ((6, 1), (7, 1)), ((7, 1), (7, 0)),
    # Dead-end branches (19 edges)
    ((0, 5), (1, 5)), ((1, 5), (1, 4)),
    ((0, 3), (0, 2)), ((0, 2), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0)), ((1, 0), (2, 0)),
    ((2, 3), (3, 3)), ((3, 3), (3, 4)),
    ((3, 1), (4, 1)),
    ((4, 5), (5, 5)), ((5, 5), (6, 5)), ((6, 5), (7, 5)), ((7, 5), (7, 4)), ((7, 4), (6, 4)), ((6, 4), (5, 4)),
    ((6, 3), (7, 3)), ((7, 3), (7, 2)),
    ((5, 0), (6, 0)),
)


def _maze_cell_center(col: int, row: int, left: int = 16, top: int = 40, cell_w: int = 56, cell_h: int = 52) -> tuple[int, int]:
    sx = left + col * cell_w + cell_w // 2
    sy = top + row * cell_h + cell_h // 2
    return sx - 240, 180 - sy


def _build_maze_svg(left: int = 16, top: int = 40, cell_w: int = 56, cell_h: int = 52, wall_t: int = 6) -> str:
    """Build a 480x360 walls-only SVG from MAZE_OPEN_EDGES (no floor rect so collisions match walls only)."""
    open_set = {frozenset(e) for e in MAZE_OPEN_EDGES}
    half = wall_t // 2
    w_px = MAZE_COLS * cell_w
    h_px = MAZE_ROWS * cell_h
    rects: list[str] = [
        # Outer perimeter walls
        f'<rect x="{left - half}" y="{top - half}" width="{w_px + wall_t}" height="{wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>',
        f'<rect x="{left - half}" y="{top + h_px - half}" width="{w_px + wall_t}" height="{wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>',
        f'<rect x="{left - half}" y="{top - half}" width="{wall_t}" height="{h_px + wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>',
        f'<rect x="{left + w_px - half}" y="{top - half}" width="{wall_t}" height="{h_px + wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>',
    ]
    # Closed vertical internal walls
    for r in range(MAZE_ROWS):
        for c in range(MAZE_COLS - 1):
            if frozenset(((c, r), (c + 1, r))) not in open_set:
                x = left + (c + 1) * cell_w - half
                y = top + r * cell_h - half
                rects.append(
                    f'<rect x="{x}" y="{y}" width="{wall_t}" height="{cell_h + wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>'
                )
    # Closed horizontal internal walls
    for r in range(MAZE_ROWS - 1):
        for c in range(MAZE_COLS):
            if frozenset(((c, r), (c, r + 1))) not in open_set:
                x = left + c * cell_w - half
                y = top + (r + 1) * cell_h - half
                rects.append(
                    f'<rect x="{x}" y="{y}" width="{cell_w + wall_t}" height="{wall_t}" fill="#334155" stroke="#0F172A" stroke-width="1"/>'
                )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360" viewBox="0 0 480 360">'
        + "".join(rects)
        + "</svg>"
    )


def _maze() -> ScratchProject:
    """迷宫：8×6 真实生成树迷宫，方向键或 WASD 移动穿越岔路与死胡同，碰到终点星星胜利。"""
    p = ScratchProject.new(backdrop="grid")
    status = p.add_var("状态", "进行中", show=True, x=16, y=4)
    win_bc = "通关"
    start_x, start_y = _maze_cell_center(*MAZE_START)
    goal_x, goal_y = _maze_cell_center(*MAZE_GOAL)

    p.stage.add_backdrop_preset("gameover", name="win_bg", color="#064E3B", accent="#34D399", label="恭喜通关！", subtitle="点击绿旗再玩一次")
    p.stage.add_sound_preset("win", "win")
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("grid"),
        B.set_var(status, "进行中"),
    )
    p.stage.add_script(
        B.when_broadcast(win_bc),
        B.set_var(status, "通关！"),
        B.switch_backdrop("win_bg"),
        B.play_sound_until_done("win"),
        B.stop("all"),
    )

    hero = p.add_sprite("探险家", x=start_x, y=start_y, size=40, costume="rocket", rotation_style="don't rotate")
    hero.add_script(
        B.when_flag_clicked(),
        B.go_to(start_x, start_y),
        B.show(),
        B.forever(
            B.if_(B.or_(B.key_pressed("up arrow"), B.key_pressed("w")), B.change_y(5), B.if_(B.touching("墙壁"), B.change_y(-5))),
            B.if_(B.or_(B.key_pressed("down arrow"), B.key_pressed("s")), B.change_y(-5), B.if_(B.touching("墙壁"), B.change_y(5))),
            B.if_(B.or_(B.key_pressed("left arrow"), B.key_pressed("a")), B.change_x(-5), B.if_(B.touching("墙壁"), B.change_x(5))),
            B.if_(B.or_(B.key_pressed("right arrow"), B.key_pressed("d")), B.change_x(5), B.if_(B.touching("墙壁"), B.change_x(-5))),
            B.if_on_edge_bounce(),
            B.if_(
                B.touching("终点"),
                B.hide(),
                B.broadcast(win_bc),
                B.stop("this script"),
            ),
        ),
    )
    hero.add_script(
        B.when_broadcast(win_bc),
        B.hide(),
        B.stop("other scripts in sprite"),
    )

    wall = p.add_sprite("墙壁", x=0, y=0, size=100, costume="rect", costume_color="#334155")
    wall.data["costumes"] = []
    wall.add_costume_svg("maze_wall", _build_maze_svg(), 240, 180)
    wall.add_script(B.when_flag_clicked(), B.switch_costume("maze_wall"), B.go_to(0, 0), B.show())
    wall.add_script(B.when_broadcast(win_bc), B.hide())
    p.prune_unused_assets()

    goal = p.add_sprite("终点", x=goal_x, y=goal_y, size=50, costume="star")
    goal.add_script(
        B.when_flag_clicked(),
        B.go_to(goal_x, goal_y),
        B.show(),
        B.forever(B.turn_right(3)),
    )
    goal.add_script(
        B.when_broadcast(win_bc),
        B.hide(),
        B.stop("other scripts in sprite"),
    )
    p.auto_layout()
    return p


def _snake() -> ScratchProject:
    """贪吃蛇：20px 精确网格、方向缓冲防掉头、步数计数蛇身、红/金苹果、三状态一键重开与合成音效。"""
    # 1. Custom 480x360 checkered arena backdrop (exact 20x20 grid: cols x=-200..200, rows y=-140..140)
    tiles = [
        '<rect width="480" height="360" fill="#0B1F1A"/>',
        '<rect x="26" y="26" width="428" height="308" rx="8" fill="#10B981" opacity="0.22"/>',
    ]
    for row in range(15):
        for col in range(21):
            tx = 30 + col * 20
            ty = 30 + row * 20
            fill = "#123027" if (row + col) % 2 == 0 else "#0E2720"
            tiles.append(f'<rect x="{tx}" y="{ty}" width="20" height="20" fill="{fill}"/>')
    tiles.append('<rect x="30" y="30" width="420" height="300" fill="none" stroke="#10B981" stroke-width="3"/>')
    arena_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360" viewBox="0 0 480 360">'
        + "".join(tiles)
        + "</svg>"
    )

    p = ScratchProject.new(backdrop="blank", backdrop_name="tmp_bg")
    p.stage.data["costumes"] = []
    p.stage.add_costume_svg("arena", arena_svg, 240, 180)
    p.stage.add_backdrop_preset(
        "gameover",
        name="gameover",
        color="#0B1320",
        accent="#10B981",
        label="游戏结束",
        subtitle="按空格键再来一局",
    )
    p.prune_unused_assets()

    # Stage audio
    start_wav = assets.synth_melody([(392.0, 0.07), (523.25, 0.07), (659.25, 0.14)], waveform="triangle", volume=0.4)
    p.stage.add_sound_wav("start", start_wav)
    p.stage.add_sound_preset("gameover", "gameover")

    # Global variables & non-overlapping top-bar monitors (sit in y=4..28 above the arena!)
    score = p.add_var("得分", 0, show=True, x=30, y=4)
    best = p.add_var("最高分", 0, show=True, x=185, y=4)
    length = p.add_var("长度", 3, show=True, x=350, y=4)
    state = p.add_var("游戏状态", 0, show=False)  # 0=准备 1=进行 2=结束
    step = p.add_var("步数", 0, show=False)
    interval = p.add_var("移动间隔", 0.2, show=False)
    cur_dir = p.add_var("当前方向", 90, show=False)
    target_dir = p.add_var("目标方向", 90, show=False)
    head_x = p.add_var("头X", 0, show=False)
    head_y = p.add_var("头Y", 0, show=False)

    bc_start = "开始游戏"
    bc_over = "游戏结束"

    # Stage scripts: init, space start/restart (set state=1 BEFORE broadcasting!), gameover
    p.stage.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("arena"),
        B.set_var(score, 0),
        B.set_var(length, 3),
        B.set_var(step, 0),
        B.set_var(interval, 0.2),
        B.set_var(cur_dir, 90),
        B.set_var(target_dir, 90),
        B.set_var(head_x, 0),
        B.set_var(head_y, 0),
        B.set_var(state, 0),
    )
    p.stage.add_script(
        B.when_key_pressed("space"),
        B.if_(
            B.neq(state, 1),
            B.switch_backdrop("arena"),
            B.set_var(score, 0),
            B.set_var(length, 3),
            B.set_var(step, 0),
            B.set_var(interval, 0.2),
            B.set_var(cur_dir, 90),
            B.set_var(target_dir, 90),
            B.set_var(head_x, 0),
            B.set_var(head_y, 0),
            B.set_var(state, 1),
            B.start_sound("start"),
            B.broadcast(bc_start),
            B.wait_until(B.not_(B.key_pressed("space"))),
        ),
    )
    p.stage.add_script(
        B.when_broadcast(bc_over),
        B.if_(B.eq(state, 1),
            B.set_var(state, 2),
            B.if_(B.gt(score, best), B.set_var(best, score)),
            B.switch_backdrop("gameover"),
            B.play_sound_until_done("gameover"),
        ),
    )

    # 2. Sprite: 蛇头 (18x18 SVG inset inside 20x20 grid, facing right=90°)
    head_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">'
        '<path d="M16,9 L18,7 M16,9 L18,11" stroke="#F43F5E" stroke-width="1.3" stroke-linecap="round"/>'
        '<rect x="1" y="1" width="15" height="16" rx="6" fill="#34D399" stroke="#065F46" stroke-width="1.5"/>'
        '<circle cx="11.5" cy="5.5" r="2.2" fill="#FFFFFF"/>'
        '<circle cx="12.2" cy="5.5" r="1.1" fill="#0F172A"/>'
        '<circle cx="11.5" cy="12.5" r="2.2" fill="#FFFFFF"/>'
        '<circle cx="12.2" cy="12.5" r="1.1" fill="#0F172A"/>'
        "</svg>"
    )
    head = p.add_sprite("蛇头", x=0, y=0, size=100, direction=90, rotation_style="all around")
    head.data["costumes"] = []
    head.add_costume_svg("snake_head", head_svg, 9, 9)
    head.add_sound_preset("hit", "hit")

    head.add_script(
        B.when_flag_clicked(),
        B.go_to(0, 0),
        B.point_in_dir(90),
        B.go_to_layer("front"),
        B.show(),
        B.say("按空格开始！(方向键 / WASD)"),
    )
    head.add_script(
        B.when_broadcast(bc_start),
        B.say(""),
        B.go_to(0, 0),
        B.point_in_dir(90),
        B.go_to_layer("front"),
        B.show(),
        B.forever(
            B.if_(B.neq(state, 1), B.stop("this script")),
            # Save old head position for body clone
            B.set_var(head_x, B.x_pos()),
            B.set_var(head_y, B.y_pos()),
            # Commit buffered direction and step counter
            B.set_var(cur_dir, target_dir),
            B.point_in_dir(cur_dir),
            B.change_var(step, 1),
            B.create_clone("蛇身"),
            # Integer-exact 20px movement
            B.if_(B.eq(cur_dir, 0), B.change_y(20)),
            B.if_(B.eq(cur_dir, 180), B.change_y(-20)),
            B.if_(B.eq(cur_dir, -90), B.change_x(-20)),
            B.if_(B.eq(cur_dir, 90), B.change_x(20)),
            # Wall & self collision check
            B.if_(
                B.or_(
                    B.or_(B.gt(B.x_pos(), 200), B.lt(B.x_pos(), -200)),
                    B.or_(B.gt(B.y_pos(), 140), B.lt(B.y_pos(), -140)),
                ),
                B.start_sound("hit"),
                B.broadcast(bc_over),
                B.stop("this script"),
            ),
            B.if_(
                B.touching("蛇身"),
                B.start_sound("hit"),
                B.broadcast(bc_over),
                B.stop("this script"),
            ),
            B.wait(interval),
        ),
    )
    head.add_script(
        B.when_broadcast(bc_over),
        B.say(""),
        B.hide(),
    )
    # Dedicated polling loop for responsive WASD + Arrow keys alongside hat blocks
    head.add_script(
        B.when_broadcast(bc_start),
        B.forever(
            B.if_(B.neq(state, 1), B.stop("this script")),
            B.if_(B.and_(B.or_(B.key_pressed("up arrow"), B.key_pressed("w")), B.neq(cur_dir, 180)), B.set_var(target_dir, 0)),
            B.if_(B.and_(B.or_(B.key_pressed("down arrow"), B.key_pressed("s")), B.neq(cur_dir, 0)), B.set_var(target_dir, 180)),
            B.if_(B.and_(B.or_(B.key_pressed("left arrow"), B.key_pressed("a")), B.neq(cur_dir, 90)), B.set_var(target_dir, -90)),
            B.if_(B.and_(B.or_(B.key_pressed("right arrow"), B.key_pressed("d")), B.neq(cur_dir, -90)), B.set_var(target_dir, 90)),
        ),
    )
    # Anti-180° buffered direction controls (Arrow keys + WASD)
    for key_up in ("up arrow", "w"):
        head.add_script(
            B.when_key_pressed(key_up),
            B.if_(B.and_(B.eq(state, 1), B.neq(cur_dir, 180)), B.set_var(target_dir, 0)),
        )
    for key_dn in ("down arrow", "s"):
        head.add_script(
            B.when_key_pressed(key_dn),
            B.if_(B.and_(B.eq(state, 1), B.neq(cur_dir, 0)), B.set_var(target_dir, 180)),
        )
    for key_lt in ("left arrow", "a"):
        head.add_script(
            B.when_key_pressed(key_lt),
            B.if_(B.and_(B.eq(state, 1), B.neq(cur_dir, 90)), B.set_var(target_dir, -90)),
        )
    for key_rt in ("right arrow", "d"):
        head.add_script(
            B.when_key_pressed(key_rt),
            B.if_(B.and_(B.eq(state, 1), B.neq(cur_dir, -90)), B.set_var(target_dir, 90)),
        )

    # 3. Sprite: 蛇身 (17x17 SVG inset inside 20x20 grid, step-counter clone lifecycle)
    body_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="17" height="17" viewBox="0 0 17 17">'
        '<rect x="1" y="1" width="15" height="15" rx="5" fill="#10B981" stroke="#065F46" stroke-width="1.3"/>'
        '<rect x="3.5" y="3.5" width="5" height="3" rx="1.5" fill="#A7F3D0" opacity="0.6"/>'
        "</svg>"
    )
    body = p.add_sprite("蛇身", x=0, y=0, size=100, visible=False, rotation_style="don't rotate")
    body.data["costumes"] = []
    body.add_costume_svg("snake_body", body_svg, 8.5, 8.5)
    born_step = body.add_var("出生步数", 0, show=False)

    body.add_script(B.when_flag_clicked(), B.hide())
    body.add_script(
        B.when_broadcast(bc_start),
        B.hide(),
        B.delete_clone(),
    )
    body.add_script(
        B.when_clone_starts(),
        B.set_var(born_step, step),
        B.go_to(head_x, head_y),
        B.show(),
        B.wait_until(
            B.or_(
                B.gte(B.sub(step, born_step), length),
                B.neq(state, 1),
            ),
        ),
        B.delete_clone(),
    )

    # 4. Sprite: 苹果 (18x18 red apple, bounded warp random spawn)
    apple_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">'
        '<path d="M9,4 Q10,1.5 11.5,1.8" fill="none" stroke="#92400E" stroke-width="1.6" stroke-linecap="round"/>'
        '<ellipse cx="11.8" cy="3" rx="2.6" ry="1.4" fill="#4ADE80" transform="rotate(-25 11.8 3)"/>'
        '<circle cx="9" cy="10.2" r="6.4" fill="#EF4444" stroke="#991B1B" stroke-width="1.3"/>'
        '<circle cx="6.8" cy="8.2" r="1.5" fill="#FFFFFF" opacity="0.55"/>'
        "</svg>"
    )
    apple = p.add_sprite("苹果", x=100, y=0, size=100, visible=False, rotation_style="don't rotate")
    apple.data["costumes"] = []
    apple.add_costume_svg("red_apple", apple_svg, 9, 9)
    eat_wav = assets.synth_melody([(783.99, 0.05), (1046.5, 0.1)], waveform="triangle", volume=0.45)
    apple.add_sound_wav("eat", eat_wav)
    tries_a = apple.add_var("尝试", 0, show=False)

    apple.add_script(
        B.define("随机位置", warp=True),
        B.set_var(tries_a, 0),
        B.go_to(B.mul(B.random(-10, 10), 20), B.mul(B.random(-7, 7), 20)),
        B.repeat_until(
            B.or_(
                B.not_(B.or_(B.touching("蛇头"), B.touching("蛇身"))),
                B.gt(tries_a, 30),
            ),
            B.change_var(tries_a, 1),
            B.go_to(B.mul(B.random(-10, 10), 20), B.mul(B.random(-7, 7), 20)),
        ),
    )
    apple.add_script(B.when_flag_clicked(), B.hide())
    apple.add_script(
        B.when_broadcast(bc_start),
        B.call("随机位置"),
        B.show(),
        B.forever(
            B.if_(B.neq(state, 1), B.hide(), B.stop("this script")),
            B.if_(
                B.touching("蛇头"),
                B.start_sound("eat"),
                B.change_var(score, 1),
                B.change_var(length, 1),
                B.if_(B.gt(interval, 0.07), B.change_var(interval, -0.008)),
                B.call("随机位置"),
            ),
        ),
    )
    apple.add_script(B.when_broadcast(bc_over), B.hide())

    # 5. Sprite: 金苹果 (18x18 bonus golden apple: every 8..12s, stays ~6s, +3 score, +2 length)
    gold_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">'
        '<path d="M9,4 Q10,1.5 11.5,1.8" fill="none" stroke="#92400E" stroke-width="1.6" stroke-linecap="round"/>'
        '<ellipse cx="11.8" cy="3" rx="2.6" ry="1.4" fill="#34D399" transform="rotate(-25 11.8 3)"/>'
        '<circle cx="9" cy="10.2" r="6.4" fill="#FACC15" stroke="#B45309" stroke-width="1.4"/>'
        '<circle cx="6.8" cy="8.2" r="1.6" fill="#FEF9C3" opacity="0.85"/>'
        '<polygon points="9,7 9.9,9.3 12.2,9.3 10.3,10.7 11,13 9,11.6 7,13 7.7,10.7 5.8,9.3 8.1,9.3" fill="#FFFFFF" opacity="0.7"/>'
        "</svg>"
    )
    gold = p.add_sprite("金苹果", x=-100, y=60, size=100, visible=False, rotation_style="don't rotate")
    gold.data["costumes"] = []
    gold.add_costume_svg("gold_apple", gold_svg, 9, 9)
    bonus_wav = assets.synth_melody([(587.33, 0.055), (880.0, 0.055), (1174.66, 0.14)], waveform="triangle", volume=0.45)
    gold.add_sound_wav("bonus", bonus_wav)
    tries_g = gold.add_var("尝试", 0, show=False)
    ttl_g = gold.add_var("停留计数", 0, show=False)

    gold.add_script(
        B.define("随机位置", warp=True),
        B.set_var(tries_g, 0),
        B.go_to(B.mul(B.random(-10, 10), 20), B.mul(B.random(-7, 7), 20)),
        B.repeat_until(
            B.or_(
                B.not_(B.or_(B.or_(B.touching("蛇头"), B.touching("蛇身")), B.touching("苹果"))),
                B.gt(tries_g, 30),
            ),
            B.change_var(tries_g, 1),
            B.go_to(B.mul(B.random(-10, 10), 20), B.mul(B.random(-7, 7), 20)),
        ),
    )
    gold.add_script(B.when_flag_clicked(), B.hide())
    gold.add_script(
        B.when_broadcast(bc_start),
        B.hide(),
        B.forever(
            B.wait(B.random(8, 12)),
            B.if_(B.neq(state, 1), B.hide(), B.stop("this script")),
            B.call("随机位置"),
            B.set_var(ttl_g, 120),
            B.show(),
            B.repeat_until(
                B.or_(B.or_(B.touching("蛇头"), B.lte(ttl_g, 0)), B.neq(state, 1)),
                B.wait(0.05),
                B.change_var(ttl_g, -1),
            ),
            B.if_(
                B.and_(B.eq(state, 1), B.touching("蛇头")),
                B.start_sound("bonus"),
                B.change_var(score, 3),
                B.change_var(length, 2),
            ),
            B.hide(),
        ),
    )
    gold.add_script(B.when_broadcast(bc_over), B.hide())

    p.prune_unused_assets()
    p.auto_layout()
    return p
