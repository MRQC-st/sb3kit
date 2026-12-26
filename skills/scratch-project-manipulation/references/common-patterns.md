# 常用操作模式（优先使用 `sb3kit`）

> 推荐使用 `sb3kit` 的 `ScratchProject` / `Target` / `B.*` API，它已自动处理 `topLevel`、`parent`/`next` 双向指针、`shadow` 菜单、扩展注册、子树清理与原子保存。

## 用 `sb3kit` 创建/修改

见 [dsl-api.md](dsl-api.md) 与 [cli-reference.md](cli-reference.md)。

```python
from sb3kit import ScratchProject, B

p = ScratchProject.load("copy.sb3")
best = p.add_var("最高分", 0, show=True)
bird = p.get_target("小鸟")
bird.add_sound_preset("jump", "jump_sfx")
bird.add_script(B.when_key_pressed("space"), B.start_sound("jump_sfx"))
p.save("patched.sb3", validate=True)
```

## 底层手写 `project.json` 时的正确写法（参考）

若脱离 `sb3kit` 直接操作字典，务必遵守以下不变量：

```python
import uuid

def new_id():
    return uuid.uuid4().hex[:16]

def make_block(opcode, inputs=None, fields=None, parent=None, top_level=False, x=0, y=0):
    d = {
        "opcode": opcode,
        "next": None,
        "parent": parent,
        "inputs": inputs or {},
        "fields": fields or {},
        "shadow": False,
        "topLevel": top_level,
    }
    if top_level:
        d["x"] = x
        d["y"] = y
    return d

def link_blocks(blocks_dict, ordered_ids, x=40, y=40):
    for i, bid in enumerate(ordered_ids):
        b = blocks_dict[bid]
        if i == 0:
            b["topLevel"] = True
            b["parent"] = None
            b["x"] = x
            b["y"] = y
        else:
            b["topLevel"] = False
            b["parent"] = ordered_ids[i - 1]
            b.pop("x", None)
            b.pop("y", None)
        b["next"] = ordered_ids[i + 1] if i + 1 < len(ordered_ids) else None

def make_c_block(blocks_dict, opcode, cond_id, substack_first_id, parent=None, top_level=False):
    cid = new_id()
    inputs = {"SUBSTACK": [2, substack_first_id]}
    if cond_id is not None:
        inputs["CONDITION"] = [2, cond_id]
        blocks_dict[cond_id]["parent"] = cid
        blocks_dict[cond_id]["topLevel"] = False
        blocks_dict[cond_id].pop("x", None)
        blocks_dict[cond_id].pop("y", None)
    if substack_first_id is not None:
        blocks_dict[substack_first_id]["parent"] = cid
        blocks_dict[substack_first_id]["topLevel"] = False
        blocks_dict[substack_first_id].pop("x", None)
        blocks_dict[substack_first_id].pop("y", None)
    blocks_dict[cid] = make_block(opcode, inputs=inputs, parent=parent, top_level=top_level)
    return cid
```

- 删除积木时不能只 `del blocks[id]`，必须同时清理其 `inputs` 拥有的报告块/菜单影子块，并在父块引用该块时（无论在 `next` 还是 `inputs[k]`）解除引用。请直接使用 `target.remove_block_subtree(bid)` 或 `target.remove_script(top_id)`。
