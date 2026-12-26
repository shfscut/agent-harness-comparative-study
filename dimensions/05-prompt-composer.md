# 维度 5：提示词组装（AGENTS.md 与 Skills）

> 对应课程：10｜提示词组装：AGENTS.md 与 Skills
> 课程代码：`ch10/py-tiny-claw/src/tiny_claw/context/composer.py`、`skill.py`；最终版：[`context/composer.py`](../harness/src/tiny_claw/context/composer.py)、[`context/skill.py`](../harness/src/tiny_claw/context/skill.py)
> 来源说明：**依据 ch09 → ch10 的 Python 代码 diff 整理，没有读到本讲正文。** 课程的设计意图、作者的取舍理由待补充。

## 一句话结论

**System Prompt 不再写死成一句话，而是由 `PromptComposer` 在每次 `run` 开始时拼出来：核心身份和纪律 + 工作区的 `AGENTS.md` + `.claw/skills/**/SKILL.md` 里的全部技能。所有内容一次性全文塞进 system 消息。**

## 5.1 三层拼装

```python
class PromptComposer:
    def build(self) -> Message:
        parts = [CORE_IDENTITY]                          # ① 写死在代码里：身份 + 6 条核心纪律
        if AGENTS.md 存在:
            parts += ["# 项目专属指南 (来自 AGENTS.md)",   # ② 工作区根目录的 AGENTS.md，原文包在 ```markdown 里
                      "你的行为必须绝对符合以下要求", content]
        parts.append(self.skill_loader.load_all())       # ③ 所有 Skill 的全文
        return Message(role=Role.SYSTEM, content="".join(parts))
```

| 层 | 来源 | 内容 |
|---|---|---|
| 核心身份 | 代码常量 `CORE_IDENTITY` | 身份、极简风格，以及 6 条纪律：用 `ls` / `test -f` 判断文件是否存在、新建文件用 write_file、改之前先读、报错时读 stderr 自行修正、用中文回复 |
| 项目规范 | `work_dir/AGENTS.md` | 项目自己的架构约定和禁忌（演示：API 必须返回 `code` + `message`，报错必须是中文，不许删根目录文件） |
| 技能 | `work_dir/.claw/skills/**/SKILL.md` | 每个技能渲染成“名称 / 触发条件 / 执行指南” |

在引擎里，ch10 把 `PromptComposer(work_dir)` 放在 `__init__` 里，`run` 时调用 `build()`；ch11 改成在 `run(session)` 里按 `session.work_dir` 现场创建（见[维度 6](06-session-memory.md)）。

## 5.2 Skill 的格式与加载

```markdown
---
name: git-workflow
description: 当人类用户要求你"提交代码"、"保存变更"或执行 Git 相关操作时，必须使用此技能。
---
# 提交流程 SOP
1. 先 git status ……
2. commit message 必须以 Emoji 开头 ……
```

- `SkillLoader` 用 `os.walk` 递归扫描 `.claw/skills/`，按字典序找出所有 `SKILL.md`。
- frontmatter 只做逐行的 `name:` / `description:` 前缀匹配，不是真正的 YAML 解析。没有 frontmatter 时，名称是 `Unknown Skill`，整个文件当正文。
- 拼好的结果不足 50 个字符就当作没有技能（相当于只有标题）。
- `description` 写成触发条件（“当用户要求……时，必须使用”），**由模型自己判断什么时候适用**，代码不做匹配。

## 5.3 演进到最终版（供参考）

- `CORE_IDENTITY` 重写成通用的“驾驭工程”编程助手：强调只用 4 个原语工具、先思考再行动、如实报告失败、同一操作连续失败 3 次就换思路或求助。
- 新增 `plan_mode`：打开时追加一大段 Plan 模式说明（PLAN.md / TODO.md 外部化状态，第 13 讲）。
- `build()` 返回字符串，不再返回 Message；AGENTS.md 不再包在代码块里。
- Skill 没有 `name` 就直接丢弃，不再用 `Unknown Skill` 兜底。

## 5.4 从代码里能看到的局限（对比时重点关注）

- **技能全量注入**：所有 SKILL.md 的正文都塞进 system prompt。技能一多，每一轮都要付这部分 token，也会稀释注意力。没有“只放描述、用到时再读正文”的渐进加载（progressive disclosure）。
- **只认工作区根目录的一个 AGENTS.md**：没有用户全局级别（`~/.xxx/AGENTS.md`），也没有子目录级别的分层规则，不支持 `@import` 引用其他文件。
- **每次 `run` 读一次**：任务进行中修改 AGENTS.md 不会生效；但也不会缓存，下一次 `run` 立即生效。
- **没有长度上限**：AGENTS.md 或技能文件很大时会直接把 system prompt 撑大（第 12 讲的 Compactor 也不压缩 system 消息）。
- **注入的内容不加区分地信任**：工作区里的 AGENTS.md / SKILL.md 来自谁就听谁的。克隆一个陌生仓库，它的 AGENTS.md 就能直接改写 Agent 的行为（提示词注入的入口）。
- **技能只能写 Markdown 指令**：不能附带脚本、资源文件，也不能限制技能可用的工具。
- **frontmatter 解析很脆弱**：多行 description、带引号的值都处理不了。

## 学习其他 Agent 时的对比问题

1. **系统提示词结构**：有哪几层（内置身份、工具说明、环境信息、项目规则、用户规则、技能）？顺序和优先级是什么？
2. **项目规则文件**：叫什么名字（AGENTS.md / CLAUDE.md / .cursorrules）？支持哪些层级（全局 / 项目 / 子目录 / 本地不提交）？子目录的规则什么时候加载？
3. **引用与模块化**：规则文件能否 `@import` 其他文件？有没有长度限制或告警？
4. **Skill 机制**：技能是全量注入，还是只注入描述、按需读取正文？由谁决定触发（模型自主 / 用户 `/命令` / 关键词）？
5. **技能能力边界**：技能能否附带脚本和资源？能否声明自己可用的工具？
6. **动态信息**：当前日期、git 状态、操作系统、目录结构这类环境信息，是放在 system prompt 里，还是作为消息注入？
7. **刷新时机**：规则文件改了以后，是否在当前会话中途生效？
8. **信任边界**：怎么防止不可信仓库里的规则文件劫持 Agent？
9. **缓存友好**：system prompt 中稳定的部分和变化的部分是否分开，以利用 prompt caching？
