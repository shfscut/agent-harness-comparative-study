# 维度 5：提示词组装（AGENTS.md 与 Skills）

> 对应课程：10｜提示词组装：AGENTS.md 与 Skills
> 代码：[`context/composer.py`](../harness/src/tiny_claw/context/composer.py)、[`context/skill.py`](../harness/src/tiny_claw/context/skill.py)
> 来源：仅依据 Python 代码整理，没有读到本讲正文，课程的设计意图待补充。

## 一句话结论

**System Prompt 不写死，而是每次 `run` 开始时由 `PromptComposer` 拼出来：核心身份 + 项目的 `AGENTS.md` + 全部 Skills。**

## 为什么需要

每个项目的规范和流程都不同。写死在代码里，换个项目就要改 Harness；放进工作区的文件，用户改文件就能改变 Agent 的行为。

## 怎么实现

```python
def build(self) -> str:
    parts = [CORE_IDENTITY]                      # 1. 代码里的身份和行为准则
    if self.plan_mode:
        parts.append(PLAN_MODE_SECTION)          # 2. 可选的 Plan Mode 规范（第 13 讲）
    if AGENTS.md 存在且非空:
        parts.append(AGENTS.md 全文)              # 3. 项目规范
    parts.append(self.skill_loader.load_all())   # 4. 所有 Skill 的全文
    return "\n\n".join(parts)
```

1. **AGENTS.md**：只读工作区根目录的那一个。
2. **Skill**：递归查找 `.claw/skills/` 下的 `SKILL.md`。文件头部的 `name` 和 `description` 说明它是什么、何时用，后面是操作步骤。没有 `name` 的会被丢弃。
3. **由模型判断何时使用 Skill**：代码不做匹配，所以 `description` 要写成触发条件，例如“当用户要求提交代码时使用”。

## 主要局限

- **Skill 全文注入**：技能越多，每一轮的 Token 越多，也越分散注意力。没有“先放描述，用到再读正文”的按需加载。
- **无条件信任工作区文件**：陌生仓库里的 `AGENTS.md` 可以直接改变 Agent 的行为，是提示词注入的入口。
- **没有长度上限**：文件很大时会直接撑大 System Prompt，而主循环的[上下文压缩](07-context-compaction.md)不处理这部分。

## 学习其他 Agent 时的对比问题

1. 项目规则支持哪些层级（全局、项目、子目录）？
2. Skill 是全文注入，还是按需加载？由谁触发？
3. 怎么防止不可信仓库的规则文件劫持 Agent？
