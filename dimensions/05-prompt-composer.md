# 维度 5：提示词组装（AGENTS.md 与 Skills）

> 对应课程：10｜提示词组装：AGENTS.md 与 Skills
> 代码：[`context/composer.py`](../harness/src/tiny_claw/context/composer.py)、[`context/skill.py`](../harness/src/tiny_claw/context/skill.py)
> 来源：仅依据 Python 代码整理，没有读到本讲正文。“为什么”的部分是我根据代码的理解，不是作者原话。

## 一句话结论

**System Prompt 不写死在代码里，而是每次任务开始时现拼：Harness 自带的行为准则 + 项目的 `AGENTS.md` + 项目的 Skills。用户改文件，就能改变 Agent 的行为。**

## 为什么需要

System Prompt 是每次请求都放在最前面的一段话，告诉模型“你是谁、该遵守什么”。前面几讲它只是代码里的一个字符串，对所有项目都一样。

但真实项目各有各的规矩：这个项目的报错必须用中文，那个项目的提交信息必须带任务号。写进代码，就得为每个项目改一次 Harness；不写，用户就得在每次对话里重复说一遍。

所以要把提示词拆开：**对所有项目都成立的留在代码里，只对某个项目成立的放进那个项目的目录**，运行时再拼到一起。

## 项目的部分为什么又分成两种

| | `AGENTS.md` | Skill |
|---|---|---|
| 内容 | 一直要遵守的规则 | 做某件事的操作步骤 |
| 例子 | “API 必须返回 code 和 message” | “提交代码时，先看 status，再写提交信息……” |
| 何时生效 | 始终 | 遇到对应的任务时 |

规则少而且长期有效，一个文件就够了。操作步骤会越来越多，每次通常只用到其中一个，所以每个技能单独一个文件，并写明什么时候该用它。

## 怎么实现

每次 `run` 开始时，`PromptComposer` 按顺序拼接：

```python
def build(self) -> str:
    parts = [CORE_IDENTITY]                      # 1. 代码里的身份和行为准则
    if self.plan_mode:
        parts.append(PLAN_MODE_SECTION)          # 2. 可选的 Plan Mode 规范（第 13 讲）
    if AGENTS.md 存在且非空:
        parts.append(AGENTS.md 全文)              # 3. 项目规则
    parts.append(self.skill_loader.load_all())   # 4. 所有 Skill 的全文
    return "\n\n".join(parts)
```

因为每次任务都重新读文件，改完 `AGENTS.md`，下一次任务就会生效，不用重启。

Skill 的文件放在 `.claw/skills/` 下，名字固定叫 `SKILL.md`，格式如下：

```markdown
---
name: git-workflow
description: 当用户要求提交代码时，使用此技能
---
1. 先执行 git status ……
2. 提交信息必须 ……
```

代码不会判断该用哪个技能，它只是把所有技能都放进提示词，**由模型根据 `description` 自己判断**。所以 `description` 要写成触发条件（“当……时使用”），而不是功能介绍，否则模型不知道什么时候该用。

## 主要局限

- **所有 Skill 全文注入**：即使这次用不到，正文也会占用每一轮的 Token，还会分散模型的注意力。更省的做法是只放描述，用到时再去读正文，这里没有实现。
- **无条件信任工作区的文件**：在陌生仓库里运行时，它的 `AGENTS.md` 可以直接指挥 Agent，这是提示词注入的入口。
- **没有长度上限**：文件太大会直接撑大 System Prompt，而[上下文压缩](07-context-compaction.md)不处理这部分。

## 学习其他 Agent 时的对比问题

1. 项目规则支持哪些层级（全局、项目、子目录）？
2. Skill 是全文注入，还是按需加载？由谁触发？
3. 怎么防止不可信仓库的规则文件劫持 Agent？
