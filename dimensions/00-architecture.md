# 维度 0：整体架构：Harness 由哪几块组成

> 对应课程：01｜架构演进：从 Framework 到 Harness
> 代码：[`harness/src/tiny_claw/`](../harness/src/tiny_claw)

## 一句话结论

**Harness 就是给大模型写的一个微型操作系统。** 它不教模型怎么思考，只负责调度、内存回收、中断这些脏活。

| OS 概念 | Harness 中的对应物 |
|---|---|
| CPU | 大模型（负责思考） |
| RAM | 上下文窗口（容量有限、很贵） |
| 外设（硬盘、网卡） | 本地操作：文件读写、命令执行 |
| 内核 | Harness 引擎 |

## 为什么需要

课程认为，LangChain、AutoGen 这类框架把状态藏在黑盒里，还塞给模型几十个工具描述，容易失控。

模型已经会规划和调用工具，不需要别人替它编排流程（画 DAG、写状态机）。它缺的是一个**可控、可观测的运行环境**。

## 怎么实现

四大模块，各管一件事：

```
engine/      心脏：主循环、Reminder、Reporter
provider/    大脑：模型协议适配
tools/       手脚：Registry、基础工具、Middleware
context/     内存：Prompt 组装、Session、压缩、错误恢复
```

外围还有 `observability/`、`eval/`（度量）和 `feishu/`、`main.py`、`agentops.py`（接入渠道）。

关键是**依赖倒置**：引擎只认识 `LLMProvider` 和 `Registry`，具体的模型和工具从外面传入，所以换模型、加工具都不用改引擎。

```python
registry = Registry()
registry.register(ReadFileTool(work_dir))       # 其他工具同理
engine = AgentEngine(provider, registry, enable_thinking=False, plan_mode=True)
engine.run(prompt, session, reporter)
```

## 学习其他 Agent 时的对比问题

1. 它是 **Framework**（提供 Chain、Graph、Crew 等编排抽象）还是 **Harness**（一个循环，加上工具和上下文管理）？
2. 核心模块怎么切分？换一个模型需要改几处？
3. 状态（对话历史、计划、记忆）放在哪？外部能不能看到、改动？
