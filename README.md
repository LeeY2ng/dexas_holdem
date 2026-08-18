# dexas-holdem

德州扑克（Texas Hold'em）命令行练习工具：与 AI 打完整对局、计算胜率、录制与回放、配置自定义。

纯本地运行，无网络依赖。界面使用 [Rich](https://github.com/Textualize/rich) 渲染，胜率计算用 numpy 向量化加速。

## 功能特性

| 功能 | 说明 |
|---|---|
| 与 AI 打对局 | 完整下注流程（翻牌前/翻牌/转牌/河牌）、底池与边池、全下、摊牌结算 |
| **远程联机** | `poker serve` 主机 + `poker connect` 客户端，服务器权威，可 AI 混桌（配合 tailscale/局域网） |
| AI 对手 | 三档难度（easy / medium / hard），风格参数化（松紧/激进/诈唬/弃牌倾向）+ 位置意识 |
| 实时胜率 HUD | 打牌时左侧牌桌实时显示你的胜率/平局率/落后率 |
| 胜率计算器 | 手牌 vs 精确牌 / 范围 / 随机，支持部分公共牌，毫秒级出结果 |
| 范围分析 | `--hero-range` 计算整个范围的聚合胜率与最佳/最差组合 |
| 对局录制与回放 | `--record` 保存完整对局，`replay` 逐手回放 |
| 配置系统 | config.json + 命令行参数，三级优先级 |
| 可复现对局 | 相同随机种子产生完全相同的一局 |

## 环境要求

- Python 3.11+
- 依赖：`rich`（界面渲染）
- 可选：`numpy`（胜率计算加速，未安装时自动回退纯 Python）

## 安装

无需安装即可运行（在项目目录下）：

```bash
python3 -m poker --version
```

或安装为全局命令：

```bash
pip install -e .
poker --version
```

安装开发依赖（测试）：

```bash
pip install -e ".[dev]"
```

## 快速开始

```bash
# 打一局（默认：3 人桌、盲注 1/2、起始筹码 200、AI 中等难度）
python3 -m poker play

# 高难度 + 4 人桌 + 大盲注
python3 -m poker play --difficulty hard --players 4 --bb 4 --stack 400

# 胜率：你的手牌 vs 随机
python3 -m poker odds --hero "Ah Kh" --opp random

# 胜率：带公共牌
python3 -m poker odds --hero "As Ac" --opp "QQ, 22-55" --board "2s 3c 4d"

# 范围分析
python3 -m poker odds --hero-range "QQ+, AKs" --opp random

# 录制并回放对局
python3 -m poker play --record sess.json
python3 -m poker replay sess.json --all

# 生成可编辑配置文件
python3 -m poker config --init
```

## 命令详解

### `poker play` — 与 AI 打对局

```
用法: poker play [--config PATH] [--players N] [--sb N] [--bb N] [--stack N]
                 [--difficulty easy|medium|hard] [--seed N] [--record FILE]
```

**界面布局**：左侧为固定牌桌区（底池、当前注、公共牌、各玩家位置/剩余筹码/当前下注/手牌、实时胜率 HUD、行动横幅），右侧为行动记录。

**交互模式**（终端中）：方向键菜单操作

| 按键 | 动作 |
|---|---|
| `←` / `→` | 选择行动（fold / check / call / raise / all-in） |
| `Enter` | 确认所选行动 |
| `Esc` | 呼出退出确认框（`← →` 选择 quit/continue，`Enter` 确认，`Esc` 关闭） |

选择 `raise` 后按 `Enter` 会弹出金额输入框：输入数字、`退格` 删除、`Enter` 确认、`Esc` 取消返回菜单。非法金额会提示后重新输入。

**非交互模式**（管道/脚本，兼容旧文本输入）：

| 输入 | 动作 |
|---|---|
| `f` / `fold` | 弃牌 |
| `c` / `check` | 过牌（可过牌时） |
| `call` / `ca` | 跟注 |
| `r` | 加注到最小额度 |
| `r 20` / `raise 20` | 加注到 20 |
| `a` / `allin` | 全下 |
| `q` / `quit` | 退出（已录制的对局会保存） |

### `poker odds` — 胜率计算器

```
用法: poker odds [--hero "Ah Kh"] [--hero-range "QQ+, AKs"] [--opp SPEC]...
                 [--board "2s 3c 4d"] [--sims N]
```

不带参数时进入交互模式。`--opp` 可重复指定多个对手。

**范围语法**（逗号分隔可混用）：

| 语法 | 含义 | 示例 |
|---|---|---|
| `random` / `*` | 任意两张 | `random` |
| `QQ` | 对子 | `QQ` |
| `22-55` | 对子区间 | `22-55` |
| `QQ+` | 对子及以上 | `QQ+`（= QQ/KK/AA） |
| `AKs` | 同花 | `AKs` |
| `AKo` | 非同花 | `AKo` |
| `AK` | 任意 AK | `AK` |
| `AJs+` | 同花及以上 | `AJs+`（= AJs/AQs/AKs） |
| `AsKd` | 精确两张牌 | `AsKd` |
| 组合 | 逗号分隔 | `AKs, QQ, 22-55` |

**输出**：胜率 / 平局率 / 落后率；范围分析额外输出最佳与最差组合。

### `poker replay` — 回放对局

```
用法: poker replay FILE [--all]
```

默认逐手回放（回车继续），`--all` 一次显示全部。

### `poker serve` / `poker connect` — 远程联机

服务器权威：引擎和筹码都在主机上跑，客户端只发送行动、渲染牌桌。

```
用法（主机）:  poker serve [--port 8080] [--bind 0.0.0.0] [--token SECRET]
                        [--players N] [--ai K] [--sb N] [--bb N] [--stack N]
                        [--difficulty easy|medium|hard] [--seed N]
用法（客户端）: poker connect HOST[:PORT] [--name NAME] [--token SECRET]
```

```bash
# 主机（局域网 / tailscale）
python3 -m poker serve --port 8080 --token secret --players 4 --ai 2

# 朋友（同一 WiFi 或 tailscale 网络）
python3 -m poker connect 192.168.1.10:8080 --name Alice --token secret
python3 -m poker connect 100.64.0.1:8080    --name Bob   --token secret
```

- **跨网络推荐 tailscale**：双方安装并登录同一账号，用虚拟 IP 直接连接（免费、加密、不暴露公网）
- `--token` 必须启用：防止陌生人接入
- `--ai K` 让部分座位由 AI 填充，其余座位等待远程玩家（全部连上后开局）
- 断线玩家自动弃牌，游戏继续

### `poker config` — 配置

```
用法: poker config [--config PATH]
      poker config --init [PATH]
```

- `poker config`：查看当前生效的配置
- `poker config --init`：生成示例配置文件（默认 `config.json`）

**配置优先级**：命令行参数 > 配置文件 > 内置默认值。

**配置文件查找顺序**（取第一个存在的）：`--config` 指定 → 环境变量 `POKER_CONFIG` → `./config.json` → `~/.config/poker/config.json`

**示例配置**（`poker config --init` 生成）：

```json
{
  "game": {
    "num_players": 3,
    "human_name": "You",
    "ai_names": ["Alice", "Bob"],
    "small_blind": 1,
    "big_blind": 2,
    "starting_stack": 200
  },
  "ai": {
    "difficulty": "medium",
    "equity_sims": 300
  },
  "display": {
    "hud_sims": 10000
  },
  "random": {
    "seed": null
  }
}
```

字段说明：

| 字段 | 含义 | 默认值 |
|---|---|---|
| `game.num_players` | 总人数（含玩家），2~9 | 3 |
| `game.human_name` | 你的名字 | `"You"` |
| `game.ai_names` | AI 玩家名字列表（不足自动补齐） | `["Alice", "Bob"]` |
| `game.small_blind` / `game.big_blind` | 小盲 / 大盲 | 1 / 2 |
| `game.starting_stack` | 起始筹码（= 100 大盲） | 200 |
| `ai.difficulty` | AI 难度：`easy` / `medium` / `hard` | `"medium"` |
| `ai.equity_sims` | AI 每次翻牌后决策的模拟量 | 300 |
| `display.hud_sims` | 实时胜率 HUD 的模拟量 | 10000 |
| `random.seed` | 随机种子（`null` 为随机；设数字可复现对局） | `null` |

## 项目结构

```
dexas_holdem/
├── poker/
│   ├── __main__.py        # 入口（python -m poker）
│   ├── config.py          # 配置加载与合并
│   ├── replay.py          # 对局录制与回放
│   ├── core/              # 纯引擎：cards / evaluator / engine / equity / equity_np / range
│   ├── ai/                # AI 对手（风格参数 + 难度分级）
│   ├── cli/               # 终端界面（Rich 牌桌渲染 / 纯文本输入）
│   └── commands/          # play / odds / replay / config 命令实现
├── tests/                 # pytest 测试（94 个）
└── docs/PLAN.md           # 设计规划文档
```

## 开发与测试

```bash
python3 -m pytest tests/ -q        # 运行全部测试（94 个）
```

测试覆盖：牌型评估（含 numpy 与纯 Python 逐手一致性）、下注轮/边池/全下结算、筹码守恒压力测试、AI 动作合法性、配置优先级、录制回放往返、胜率合理性。

## 说明

- 公共牌渲染为大牌面，花色直接用 Unicode 花色符号（♠♥♦♣），红心/方块同时以红色显示；Pot 与当前注以醒目数字显示
- 筹码为整数，无浮点误差；相同随机种子下对局完全可复现
- 单挑（2 人）时按钮即小盲并先行动，符合标准规则
