# 维度 0：整体架构：Harness 由哪几块组成

> 对应课程：01｜架构演进：从 Framework 到 Harness
> 课程代码：`ch01/py-tiny-claw/src/tiny_claw/main.py`（只有骨架和 TODO）；最终版见 [`harness/`](../harness)

## 一句话结论

**Harness 就是给大模型写的一个微型操作系统。** 它不教模型怎么思考，只负责调度、内存回收、中断这些脏活。

| OS 概念 | Harness 中的对应物 |
|---|---|
| CPU | 大模型（负责思考） |
| RAM | 上下文窗口（容量有限、很贵） |
| 外设（硬盘、网卡） | 本地操作：文件读写、命令执行 |
| 内核 | Harness 引擎 |

（这个类比来自课程介绍页。）

## 课程的做法

第 1 讲的代码只有一个入口，用 TODO 写出了后面要注入的 **四大模块**：

```python
# 1. Provider       —— 大脑（模型适配）
# 2. Tool Registry  —— 手脚（工具注册与分发）
# 3. ContextManager —— 内存管理器（上下文）
# 4. AgentEngine    —— 心脏（主循环），把上面三个组装在一起
engine = AgentEngine(provider, registry, ctx_manager)
engine.run("...")
```

设计取向：

- **反框架**：不用 LangChain、AutoGen 这类“调包框架”。课程认为框架把状态藏在黑盒里，还会塞给模型几十个工具描述，导致失控。
- **模型已经会规划和调用工具了**，Harness 不需要替模型编排流程（不画 DAG、不写状态机），只需要提供一个可控、可观测的运行环境。
- **依赖倒置**：Engine 只依赖 `LLMProvider` 和 `Registry` 这两个抽象，具体模型和具体工具都是注入进来的。

最终版的分层（`harness/src/tiny_claw/`）：

```
engine/      心脏：主循环、Reminder、Reporter
provider/    大脑：模型协议适配
tools/       手脚：Registry + 原语工具 + Middleware
context/     内存：Prompt 组装、Session、压缩、错误恢复
observability/ eval/   度量：成本、Tracing、Benchmark
feishu/ main.py agentops.py   外壳：接入渠道
```

## 学习其他 Agent 时的对比问题

1. 它是 **Framework**（提供编排抽象：Chain、Graph、Crew……）还是 **Harness**（一个循环，加上工具和上下文管理）？
2. 它的核心模块怎么切分？有没有和 Provider / Tools / Context / Engine 对应的边界？
3. Engine 和具体模型、具体工具之间是否解耦？换一个模型需要改几处？
4. 状态（对话历史、计划、记忆）放在哪：进程内存、数据库，还是文件系统？外部能不能看到、改动这些状态？
5. 它是单进程 CLI、常驻服务，还是 SDK？同一个内核有没有多个外壳（CLI、IDE、IM 机器人）？
