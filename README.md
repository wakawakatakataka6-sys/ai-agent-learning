# AI Agent Learning

从零学习编程与 AI 产品研发，目标是成为能独立做出 AI 产品的研发工程师。

## 路线

1. AI 研究 Agent：拆任务、搜索、阅读、生成带来源的报告
2. 知识库 RAG：基于私人文档问答并标注出处
3. 实时语音助手：能听、能说、能打断
4. 整合上线：三个模块合成一个产品

## 进度

- [x] 阶段 0：开发环境（Python / VS Code / Git）、第一段代码、第一次调用 Gemini API、推送到 GitHub
- [x] 阶段 1：AI 研究 Agent（拆解、搜索、读全文、报告、自评、反思补搜）
- [ ] 阶段 2：知识库 RAG
- [ ] 阶段 3：实时语音助手
- [ ] 阶段 4：整合与上线

## 文件

- `hello.py`：第一段 Python 代码
- `ask_ai.py`：调用 Gemini API 提问（Key 放在 `.env` 里，不提交到仓库）
- `llm.py`：统一模型调用层，Gemini 优先、DeepSeek 兜底
- `splitter.py`：问题拆解器，把大问题拆成子问题并生成英文搜索词
- `searcher.py`：免费网页搜索工具，多引擎兜底
- `reader.py`：网页全文阅读工具，提取正文去噪音
- `researcher.py`：研究 Agent v4，拆解 -> 搜索 -> 读全文 -> 报告 -> 自评 -> 反思补搜 -> 保存到 reports/
