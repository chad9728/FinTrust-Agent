<div align="center">
  <img src="docs/assets/fintrust-banner.svg" alt="FinTrust-Agent：证据可追溯的金融文档问答" width="100%">

  <p>
    <a href="https://github.com/chad9728/FinTrust-Agent/actions/workflows/ci.yml"><img src="https://github.com/chad9728/FinTrust-Agent/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI 状态"></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-177245?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f766e?style=flat-square" alt="MIT 许可"></a>
    <img src="https://img.shields.io/badge/Runtime-standard_library-334155?style=flat-square" alt="仅使用标准库">
  </p>

  <p><a href="README.md"><strong>English</strong></a> · <strong>简体中文</strong></p>
  <p>
    <a href="#实际演示">实际演示</a> ·
    <a href="#快速开始">快速开始</a> ·
    <a href="#架构">架构</a> ·
    <a href="docs/self-review.md">自审记录</a> ·
    <a href="evals/reports/baseline.json">评测报告</a>
  </p>
</div>

FinTrust-Agent 是一个可运行的开源金融文档可靠问答 **MVP 参考实现**，重点展示证据追溯、确定性工具、明确拒答与可复现回归评测，而不是聊天界面。

> **离线、非生成式：**本项目不调用 LLM，回答仅为抽取式／模板式。`HashingEmbedder` 是**离线词汇特征哈希，不是语义向量模型**。所有内置机构、文档和数字均完全虚构，不构成投资建议或真实金融披露。

## 这个项目解决什么问题

重点不是让回答“看起来像一个模型”，而是让每个结果都能被检查：

| 能力 | 当前实现 |
|---|---|
| 证据追溯 | 文档、版本、章节、页码、锚点和内容哈希 |
| 安全计算 | 标签表格行、两个操作数、安全 AST 和完整工具轨迹 |
| 明确拒答 | 证据不足、年份不符、单位冲突、操作数歧义均不强行回答 |
| 回归评测 | 22 条合成样例，检查检索、答案、证据、计算与拒答 |

## 功能

- Python 3.10+，运行时只使用标准库。
- 按 Markdown 标题层级生成知识单元，保留 `doc_id`、`document_version`、`section_path`、`page`、`anchor`、`text`、`content_hash`、`report_period`、`effective_date`、`source_uri`、`license`。
- 支持明确声明的扁平 front matter 子集或 companion metadata JSON，优先级清晰。
- 中英文词汇分词、BM25、稳定的非语义 Hashing 向量、RRF 混合召回和可插拔重排序接口。
- 封闭参数 Schema 的安全 AST 计算器，仅支持有限数值四则运算、括号与正负号，不使用任意 `eval`。
- 有限工作流：路由、检索、证据门槛、明确拒答、双操作数计算、双报告期检索、重试、循环检测、超时和结构化工具轨迹。
- 22 条虚构评测问题：11 条可回答、11 条应拒答，覆盖时效、单位冲突、歧义和不支持的多项请求。
- 实际计算检索、拒答、答案、最终证据、证据支持回答、计算表达式和复现哈希指标，输出结构化 JSON。

## 实际演示

以下来自内置合成回归集的真实运行结果，不是虚构的产品截图。

| 问题 | 结构化结果 | 证据／保护机制 |
|---|---|---|
| 北辰银行2024年的营业收入是多少？ | `营业收入：126.0 亿元` | `beichen-bank-2024#2024-年度主要指标` |
| 比较2023年和2024年北辰银行净利润，并计算增长额。 | `38.4 - 32.0 = 6.4 亿元` | 分报告期检索＋精确计算轨迹 |
| 明远资产2025年的生效日期是什么？ | **拒答** · `effective_date_year_mismatch` | 不复用 2024 年日期，不伪造证据 |

本地运行 `PYTHONPATH=src python -m fintrust_agent.cli demo`，或直接查看[结构化 Demo 输出](evals/reports/demo.json)。

## 快速开始

无需安装依赖。在项目根目录执行：

```bash
PYTHONPATH=src python -m fintrust_agent.cli demo
PYTHONPATH=src python -m fintrust_agent.cli ask "北辰银行2024年的营业收入是多少？"
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

运行全部测试：

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

显式设置 `PYTHONPATH=src` 可避免测试发现过程依赖测试模块的导入顺序。如果选择可编辑安装，也可使用 `fintrust-agent`，但安装不是运行前提。Demo／Evaluate 资源目前按源码仓库目录加载，尚不支持从其他工作目录运行已安装命令或构建自包含 wheel。

## 架构

```mermaid
flowchart LR
    A["Markdown＋元数据"] --> B["标题层级知识单元<br/>来源信息＋SHA-256"]
    B --> C["BM25"]
    B --> D["Hashing 向量<br/>明确非语义"]
    C --> E["RRF 排名融合"]
    D --> E
    E --> F["词汇覆盖度重排序"]
    F --> G{"任务路由"}
    G -->|事实| H{"有正向证据？"}
    H -->|是| I["回答＋证据引用"]
    H -->|否| J["明确拒答＋原因"]
    G -->|计算| K["两个带标签操作数"]
    K -->|值与单位有效| L["安全 AST 计算器"]
    L --> I
    K -->|缺失或有歧义| J
    G -->|限制或工具异常| M["结构化限制／系统错误"]
```

RRF 只融合排名位置，不直接混合不可比的 BM25 与余弦原始分。详见[架构](docs/architecture.md)、[数据卡](docs/data-card.md)与[评测说明](docs/evaluation.md)。

## 当前回归结果

以下是**小型合成回归集**上的当前结果：

| 检查 | 结果 |
|---|---:|
| 可回答／应拒答样例 | 11／11 |
| Hybrid Recall@5／MRR@5 | 1.0／0.90625 |
| 答案检查／证据支持回答 | 11/11／11/11 |
| 有效计算 | 5/5 |
| 正确拒答 | 11/11 |
| 系统错误／非法证据 | 0／0 |

这些数字只是回归证据，**不代表真实金融准确率、统计泛化能力或生产可用性**。可通过上述命令复现，并查看[完整基线报告](evals/reports/baseline.json)。

## 目录

- `src/fintrust_agent/ingestion/`：Markdown 结构与元数据。
- `src/fintrust_agent/retrieval/`：BM25、非语义 Hashing 向量、RRF、重排序。
- `src/fintrust_agent/tools/`：参数校验与安全计算器。
- `src/fintrust_agent/workflows/`：确定性抽取问答状态机。
- `src/fintrust_agent/evaluation/`：指标实现。
- `examples/documents/`：三份完全虚构的 Markdown 文档。
- `evals/data/questions.json`：22 条带参照完整性校验的评测题。
- `docs/self-review.md`：已复现缺陷、修复方式和剩余限制。
- `configs/default.json`：检索与工作流限制配置。

## MVP 限制

- 只支持 UTF-8 Markdown 和扁平元数据子集，不支持 PDF、OCR 或通用表格结构重建。
- Hashing 向量只表示词汇重合，不理解同义词、语义或金融概念，不能宣传为语义向量模型。
- 工作流只识别少量中英文计算措辞及带标签的三列 Markdown 表格，不是通用 Agent 或自然语言推理系统。
- 检索和证据覆盖阈值都是启发式，仍可能错误召回、过度拒答或应拒未拒。
- 证据支持目前是知识单元级检查，不是行级语义蕴含或人工忠实性复核。
- 不提供实时行情、交易、投资推荐、LLM 生成或复杂多 Agent 行为。

扩展或引用结果前请阅读[限制说明](docs/limitations.md)。本轮缺陷、复现与修复见[自审记录](docs/self-review.md)。

## 路线图

1. 增加独立复核的合成或明确授权文档，以及对抗性样例。
2. 增加检索／重排序消融、延迟分布与版本化回归比较。
3. 增加行级引用标注、单位换算／量纲检查和人工忠实性复核。
4. 在保留离线确定性基线的前提下，通过接口增加可选模型适配器。
5. `FinTrust-Agent` 仍是工作名；作为正式作品集推广前，需完成最终命名、近似项目与商标检查。

## 贡献与许可

请参阅 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。代码采用 MIT 许可；虚构样例文档在各自元数据中声明 CC0-1.0。详见 [LICENSE](LICENSE)。
