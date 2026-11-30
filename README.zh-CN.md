# FinTrust-Agent

FinTrust-Agent 是一个可运行的开源金融文档可靠问答 **MVP 参考实现**，重点展示证据追溯、确定性工具、明确拒答与可复现回归评测，而不是聊天界面。

> **离线、非生成式：**本项目不调用 LLM，回答仅为抽取式／模板式。`HashingEmbedder` 是**离线词汇特征哈希，不是语义向量模型**。所有内置机构、文档和数字均完全虚构，不构成投资建议或真实金融披露。

## 功能

- Python 3.10+，运行时只使用标准库。
- 按 Markdown 标题层级生成知识单元，保留 `doc_id`、`document_version`、`section_path`、`page`、`anchor`、`text`、`content_hash`、`report_period`、`effective_date`、`source_uri`、`license`。
- 支持明确声明的扁平 front matter 子集或 companion metadata JSON，优先级清晰。
- 中英文词汇分词、BM25、稳定的非语义 Hashing 向量、RRF 混合召回和可插拔重排序接口。
- 封闭参数 Schema 的安全 AST 计算器，仅支持有限数值四则运算、括号与正负号，不使用任意 `eval`。
- 有限工作流：路由、检索、证据门槛、明确拒答、简单计算、多报告期检索、重试、循环检测、超时和结构化工具轨迹。
- 22 条虚构评测问题（11 条可回答、11 条应拒答），覆盖事实、计算、多步、时效、单位冲突、歧义和不支持的多项请求。
- 实际运行计算 Recall@K、MRR、拒答指标、答案检查、最终证据 Recall／HitRate、证据支持回答率、计算表达式校验和复现哈希，输出 JSON。

## 快速开始

无需安装依赖。在项目根目录执行：

```bash
PYTHONPATH=src python -m fintrust_agent.cli demo
PYTHONPATH=src python -m fintrust_agent.cli ask "北辰银行2024年的营业收入是多少？"
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

`demo` 包含事实、两个计算任务（含跨期多步任务）和一个应拒答问题。`ask` 输出包含 `answer`、`evidence`、`refused`、`reason`、`route`、`steps`、`termination` 和 `tool_traces` 的结构化 JSON。

运行全部测试：

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

显式设置 `PYTHONPATH=src` 可避免测试发现过程依赖测试模块的导入顺序；`tests/support.py` 也为使用它的测试提供路径辅助。如果选择可编辑安装，也可使用 `fintrust-agent demo`、`fintrust-agent ask ...` 和 `fintrust-agent evaluate`，但安装不是运行前提。默认 Demo／Evaluate 资源目前按源码仓库目录加载，尚不支持从其他工作目录运行已安装命令或构建自包含 wheel。

## 架构

```text
Markdown + 元数据
        ↓
标题层级知识单元 + 来源信息 + SHA-256 文本哈希
        ↓
BM25 ───────────────┐
                    ├─ RRF → 词汇覆盖度重排序
Hashing 向量 ───────┘          ↓
（明确非语义）          有限离线工作流
                       ├─ 事实 → 正向证据门槛 → 抽取／模板
                       ├─ 计算 → 标签表格行 → 安全 AST 计算器
                       └─ 跨期任务 → 各报告期有限检索 → 计算器
                                      ↓
                         回答＋证据／明确拒答＋工具轨迹
```

RRF 只融合排名位置，不直接混合不可比的 BM25 与余弦原始分。详见[架构](docs/architecture.md)、[数据卡](docs/data-card.md)与[评测说明](docs/evaluation.md)。

## 目录

- `src/fintrust_agent/ingestion/`：Markdown 结构与元数据。
- `src/fintrust_agent/retrieval/`：BM25、非语义 Hashing 向量、RRF、重排序。
- `src/fintrust_agent/tools/`：参数校验与安全计算器。
- `src/fintrust_agent/workflows/`：确定性抽取问答状态机。
- `src/fintrust_agent/evaluation/`：指标实现。
- `examples/documents/`：三份完全虚构的 Markdown 文档。
- `evals/data/questions.json`：22 条带参照完整性校验的评测题。
- `configs/default.json`：检索与工作流限制配置。

## MVP 限制

- 只支持 UTF-8 Markdown 和扁平元数据子集，不支持 PDF、OCR 或通用表格结构重建。
- Hashing 向量只表示词汇重合，不理解同义词、语义或金融概念，不能宣传为语义向量模型。
- 工作流只识别少量中英文计算措辞及带标签的三列 Markdown 表格，不是通用 Agent 或自然语言推理系统。
- 检索和证据覆盖阈值都是启发式，仍可能错误召回、过度拒答或应拒未拒。
- 22 条合成样例仅用于冒烟和回归，不证明生产效果或真实金融准确率。
- 不提供实时行情、交易、投资推荐、LLM 生成或复杂多 Agent 行为。

扩展或引用结果前请阅读[限制说明](docs/limitations.md)。本轮缺陷、复现与修复见[自审记录](docs/self-review.md)。

## 路线图

1. 增加独立复核的合成或明确授权文档，以及对抗性时效／无答案样例。
2. 增加检索／重排序消融、延迟分布与版本化回归比较。
3. 在当前知识单元级证据校验之上，增加行级引用标注、单位换算／量纲检查和人工忠实性复核。
4. 在保留离线确定性基线的前提下，通过接口增加可选模型适配器。
5. **公开发布前必须完成最终命名、近似项目与商标检查。**`FinTrust-Agent` 只是工作名，不假定任何 GitHub 用户名、仓库地址或徽章。

## 贡献与许可

请参阅 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。代码采用 MIT 许可；虚构样例文档在各自元数据中声明 CC0-1.0。详见 [LICENSE](LICENSE)。
