# W9 设计文档：多 Agent 剧本生成流水线（ScriptGen）

日期：2026-12-01
状态：待确认
参照：[Jubensha-Multi-Agent](https://github.com/tdeluna024-ui/Jubensha-Multi-Agent)（CC BY-NC-SA，仅参考结构，提示词全部自写）

## 1. 问题陈述

W8 后剧本质量成为体验瓶颈：手写三个剧本已经到头，内容扩写模式化、产出慢。
需要一个**从题材输入到可玩剧本产出**的多 Agent 流水线，且产出必须满足：

1. **结构合法**——过我们现有的 Pydantic 交叉引用校验（可解性硬门，开源界罕见的确定性验收）
2. **信息自洽**——角色 goals 与秘密一致、线索覆盖完备、无 scope 冲突
3. **真的好玩**——不是"格式正确"而是"推理成立"，需要试玩验证而非纸面审查

## 2. 流水线设计（六阶段 + 双质量门）

```
输入: {theme, players, mode, difficulty?, duration_hint?}
   │
   ▼
S1 概念策划 ConceptDesigner ──▶ CaseConcept
   │  核心诡计一句话、时代场所、死者、凶手+动机、红鲱鱼钩子×2
   ▼
S2 事实网络 FactWeaver ──▶ facts[] (schema 兼容)
   │  public/private/core 分级、keywords 种子；每人 1-2 条秘密 + 红鲱鱼事实
   ▼
S3 角色团 CastBuilder ──▶ characters[]（每角色一次调用）
   │  name/role/personality/speaking_style/backstory/timeline/goals/known_fact_ids
   │  约束：known⊆facts；凶手必知动机事实；goals 与秘密一致
   ▼
S4 线索布局 CluePlacer ──▶ clues[]
   │  地点/阶段/reveals；core facts 必须有线索或知情者覆盖
   ▼
S5 成稿与硬门 Assembly + Gates
   │  组装 YAML → Script(**data) Pydantic 校验
   │  ├─ 通过 → S5b
   │  └─ 失败 → 错误信息路由回责任 stage 的 Fixer，最多 3 轮
   ▼
S5b 时间线/不在场证明校验（确定性，借鉴 mistery_murder_ia）
   │  5 条机检规则（见 §2.1），失败路由回 FactWeaver/CastBuilder
   ▼
S6 软门：质检 Critic + 引擎试玩 Playtester
   ├─ Critic（LLM）：可解性/动机强度/红鲱鱼平衡/角色目标冲突 → 评分≥7 才放行
   └─ Playtester（★差异化）：solver agent 用真实引擎试玩——
      只看公开信息+线索，在 GameSession 上跑 auto-play，
      产出：能否收敛到正确凶手、收敛所需线索数、难度评级
   ▼
落盘: backend/app/scripts/{id}.yaml（lobby 自动出现）
```

**质量门哲学**：硬门（确定性校验）必须 100% 通过；软门（Critic/Playtest）产出报告并触发**一次**定向修订，仍不过则交付时附带警告（人做最终裁判）。

### 2.1 S5b 时间线/不在场证明校验（借鉴 [mistery_murder_ia](https://github.com/jartieda/mistery_murder_ia)，规则自实现）

配套 schema 升级（W9 一并落地，向后兼容）：

- `facts` 增加 `death_time`（"HH:MM"）与 `death_location`
- `character.timeline` 条目升级为结构化：`{time_range, location, claim_type: truth|lie|partial, note}`（旧纯文本条目仍接受，跳过机检）

五条确定性规则（不花 LLM 调用）：

1. **死亡时刻覆盖**：每个角色的行踪区间必须覆盖 `death_time`（没有 22:00 的行踪记录即不合规）
2. **目击者同地点 + 有界区间**：声称目击的角色必须与死者同地点，且给出有界观察区间
3. **凶手无死亡时刻不在场证明**：凶手若声称死亡时刻有证人/有行踪，案子逻辑崩坏
4. **谎言可戳穿**（fair-play）：`claim_type=lie|partial` 的行踪必须挂至少一条能戳穿它的线索
5. **凶器溯源唯一**：恰好一条线索承担凶器来源比对功能

动机：现有校验管"引用完整+可解"，S5b 管"时间线逻辑"——这是谋杀之谜特有的硬伤区，也是本流水线相对通用写作流水线的专业壁垒。

## 3. 架构与工程

```
backend/app/core/scriptgen/
├── pipeline.py        # 编排器：stage 依赖序、修复循环、产物落盘
├── artifacts.py       # 中间产物 Pydantic 模型（CaseConcept/CastDraft/...）
├── stages/
│   ├── concept.py     # S1
│   ├── facts.py       # S2
│   ├── cast.py        # S3（角色可并行调用）
│   ├── clues.py       # S4
│   ├── assemble.py    # S5：组装 + 校验 + fixer 路由
│   ├── alibi.py       # S5b：时间线/不在场证明 5 条确定性规则
│   ├── critic.py      # S6a：LLM 质检（复用 judge 的 JSON 解析模式）
│   └── playtest.py    # S6b：solver agent + GameSession auto-play
└── prompts.py         # 全部自写提示词（不参考 NC 许可文本）
```

- **复用现有基建**：BaseChatModel 多后端、FakeLLM 测试、judge 式 JSON 防御解析、Script schema 校验、GameSession 引擎
- **CLI 入口**：`scripts/gen_script.py --theme "民国戏班" --players 6 --mode roleplay --difficulty hard`
- **成本**：单本约 20-25 次 LLM 调用（S3 角色 5-7 次 + 修复轮 + 试玩 3-6 次）
- **测试策略**：FakeLLM 脚本化各 stage 输出 → 端到端产出合法 YAML；硬门失败→修复循环收敛测试；S5b 五条规则逐条构造反例；Playtester 指标断言

## 4. 里程碑（W9，约 2 周）

| 周 | 交付 |
|----|------|
| W9a | artifacts + S1-S4 阶段 + 硬门修复循环 + **S5b 时间线校验（含 timeline 结构化 schema 升级）** + CLI（产出合法 YAML）|
| W9b | Critic 软门 + Playtester 引擎试玩 + 端到端测试 + 文档 |

## 5. 已锁定决策（2026-12-01）

1. **入口**：CLI 先行（W9a 可用），前端生成向导留 W10
2. **试玩**：引擎级 auto-play 进 MVP（solver agent 在 GameSession 上真玩，W9b 交付）
3. **自主度**：全自动 + 修复循环（硬门失败路由修复 ≤3 轮；软门不过附警告交付，人做最终裁判）
4. **题材输入**：自由文本 theme
