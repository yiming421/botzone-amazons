# Botzone Amazons · 限时 AI 编程挑战

给一个编程智能体 30 分钟，只提供亚马逊棋规则、编译器和本地对战工具，它能写出多强的棋手？

首场实验中，GPT-6.1 Sol Max 从零编写了一份 [单文件 C++14 棋手](submissions/30min/main.cpp)，对阵 [AlphaAmazons](https://github.com/sjj118/AlphaAmazons) 取得 **26 胜 34 负**。60 局均以一方无合法走法结束。

| 开发预算 | 执黑 | 执白 | 总胜率 | 非法 / 超时 / 崩溃 | 记录 |
| --- | ---: | ---: | ---: | ---: | --- |
| 30 分钟 | 12/30 | 14/30 | 43.33% | 0 / 0 / 0 | [原始统计与源码哈希](submissions/30min/summary.json) |

棋手用 64 位位棋盘生成走法，结合领地距离和行动力评分，筛选候选后做迭代加深的 Alpha-Beta 搜索。双方完全隔开时，切换到带记忆化的区域搜索，尽量延长己方可走步数。

## 先试一手

只需要 GNU C++ 编译器。以下命令给黑方输入标准初始局面，输出起点、终点和射箭位置的六个坐标。程序每次决策后退出。

```bash
git clone https://github.com/yiming421/botzone-amazons.git
cd botzone-amazons
g++ -std=c++14 -O2 -D_BOTZONE_ONLINE submissions/30min/main.cpp -o /tmp/amazons-player
printf '1\n-1 -1 -1 -1 -1 -1\n' | /tmp/amazons-player
```

## 在本地交换黑白对战

裁判面向 x86-64 Ubuntu 或 WSL2 Ubuntu，需要 Python 3.10+、g++、util-linux、mount、libseccomp2，以及可用的非特权 Linux 用户命名空间。在普通用户下运行。如系统禁止命名空间，隔离检查会失败并停止。

```bash
# 用四个局面验证选手，不需要下载对手
python3 -I -B benchmark.py

# 下载并校验固定版本的 AlphaAmazons，再验收隔离、时钟和判罚
python3 -I -B setup_arena.py
python3 -I -B arena.py doctor

# 打一对公开测试局，也可以指定自己的单文件棋手
python3 -I -B benchmark.py --pairs 1
python3 -I -B benchmark.py path/to/main.cpp --pairs 5
```

`benchmark.py` 使用独立临时目录和固定的公开开局，支持 1–30 对。命令结束后只保留终端输出，不启动挑战计时，也不影响正式成绩。实验的隐藏种子未发布，公开测试与上表采用不同开局。

## 自己组织一次挑战

每场使用一份干净的仓库副本。默认预算 1,800 秒。要改为 43,200 秒，请在开赛前执行 `python3 -I -B setup_arena.py --long`。若要复用自己的短赛开局，追加 `--paired-with /path/to/previous/run/session.json`。仅组织者保管会话文件。

先按上节完成依赖准备与自检。以下两种方式任选其一。

### 方式一 · 用命令行或 MCP 组织

```bash
python3 -I -B arena.py status
python3 -I -B arena.py start
# 参赛者将自己的单文件棋手保存到 work/main.cpp
python3 -I -B arena.py check
python3 -I -B arena.py battle territory --pairs 2
python3 -I -B arena.py submit
# 计时结束后执行
python3 -I -B arena.py final
```

要让智能体独立参赛，可参考 [MCP 配置](mcp.example.json) 修改绝对路径，只开放 [九个工具](agent_mcp.py)。由组织者启动时钟，参赛者先调用 `status` 和 `rules`。勿将宿主终端、仓库文件、其他工具或网络权限交给参赛者。直接使用 CLI 仅适用于受信任的操作者。

### 方式二 · 自动运行 Codex 选手

[sol.py](sol.py) 依赖已登录的 Codex CLI、支持隔离动态工具的 app-server，以及有权使用指定模型和推理强度的账号。先执行 `python3 -I -B sol.py check`，通过后执行 `python3 -I -B sol.py start`。这个入口自行开赛并在到期后终评，不能事先执行 `arena.py start`。模型调用会使用账号额度，离线裁判和手动测试无需模型账号。

## 比赛口径

- [棋局与输入输出](work/RULES.md)遵循 Botzone 8×8 Amazons 简单交互。每步重启进程，1 个逻辑 CPU、256 MiB 地址空间，双方各自第一次决策限 2 秒，后续限 1 秒，包含启动耗时。
- 阅读、思考、编译、自测和提交都计入开发时间。以截止前最后一次收到 `ACCEPTED LOCAL` 的源码为准。开发对手有 random、greedy、territory 和最近一次提交。
- 终评在开发时间之外进行。30 个隐藏开局各预走 6 步，交换黑白共 60 局。结果保存在 `run/final/`。环境和计时会影响搜索深度，线下胜率不能直接换算成天梯排名。
- [沙盒](engine/box.py)使用命名空间、只读挂载、seccomp 与资源限制。它面向本机实验，不适合作为多租户代码执行服务。任何入口均不会自动上传至 Botzone。

## 对手来源

对手来自 sjj118 的 [AlphaAmazons 固定提交](https://github.com/sjj118/AlphaAmazons/blob/fa999113bc7a97c8fa71455a6b47f50ea657cf67/merged.cpp)。本仓库不分发其源码。`setup_arena.py` 从上游下载并验证 [SHA-256](engine/alpha_opponent.py)。[本地适配器](engine/alpha/driver.cpp) 使用 C++17，按完整棋谱复盘并按墙钟计时，常规步为搜索预留约 0.90 秒。每步重建搜索树，线上长时运行版本的表现可能不同。
