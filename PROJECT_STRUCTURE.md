# 重构后项目目录说明

本文说明 `Script/africast-energy-platform` 与 `Dataset` 的职责、主要入口和数据流。目录采用英文 `kebab-case`；Python 文件遵循 `snake_case`。

## 总体目录

```text
工创赛/
├─ Script/
│  └─ africast-energy-platform/
│     ├─ backend/                 后端服务与运行记录
│     │  ├─ server/              FastAPI、业务服务、复核、报告、知识图谱
│     │  └─ data/                本地 SQLite、附件和备份（运行时生成）
│     ├─ frontend/
│     │  └─ static/              HTML、CSS、原生 JavaScript 单页界面
│     ├─ research/
│     │  └─ energy-model/        当前 V3 预测与调度运行时
│     │     ├─ raw/              历史观测和预报归档
│     │     ├─ outputs/          模型权重、指标和冻结结果
│     │     ├─ case_spec.json    参考设施与约束配置
│     │     ├─ runtime.py        后端调用的 JSON 子进程入口
│     │     └─ data_model.py     光伏物理换算与太阳位置计算
│     ├─ tools/
│     │  └─ fengyun_validation/  多日风云预测效果验证工具
│     ├─ tests/                  Python、Node 和浏览器回归测试
│     ├─ scripts/                风云回放、真实样本验证和环境安装脚本
│     ├─ deploy/                 Docker、网关和反向代理示例
│     ├─ artifacts/              已记录的风云检查与验证示例
│     ├─ docs/                   当前说明、历史交付文档和界面图片
│     ├─ launch.py               本地应用入口
│     ├─ requirements.txt        已验证环境的统一锁定依赖
│     ├─ setup.cmd               创建 Python 3.12/3.13 虚拟环境
│     ├─ start-system.cmd        首次安装与启动的一键入口
│     └─ start.cmd               兼容的一键入口
└─ Dataset/
   ├─ fengyun-data/              风云数据包校验、注册表、质量与下载清单
   ├─ validation-results/        2026-11-24/25 的历史验收记录
   └─ README.md                  数据范围、入口与边界
```

## 前后端边界

`frontend/static` 只负责页面、交互与图表，通过 `/api/*` 访问服务，不直接读取模型或数据文件。`backend/server` 负责请求校验、用户隔离、持久化、复核和报告；耗时数值计算通过 `research/energy-model/runtime.py` 的标准输入/输出 JSON 边界执行。

这种边界使前端可独立替换为其他框架，也使研究模型可在不改动页面代码的情况下迭代。当前仍由 FastAPI 同源托管静态文件，以避免额外部署依赖，但源码目录和运行职责已经分离。

## 关键入口

| 目标 | 文件或命令 |
|---|---|
| 一键启动 | `start-system.cmd`（自动安装依赖并打开浏览器） |
| 手动启动 | `python launch.py` |
| 后端应用工厂 | `backend/server/main.py` |
| 前端首页 | `frontend/static/energy.html` |
| 数值计算入口 | `research/energy-model/runtime.py` |
| 设施参数 | `research/energy-model/case_spec.json` |
| 风云数据入库 | `research/energy-model/fengyun_data.py` |
| 风云验证 | `tools/fengyun_validation/run_validation.py` |
| 全量 Python 测试 | `python -m unittest discover -s tests -v` |

## 数据与产物约定

- `Dataset/fengyun-data` 保存轻量清单、SHA256、注册表和下载说明，不保存超过 5 GB 的原始 NC 数据包。
- 原始 FY-4B 数据通过 `AFRICAST_FENGYUN_ROOT` 指向外部 `FY4B_AGRI_SSR` 目录。
- `backend/data` 是本地运行状态，不是训练数据；除说明文件外应忽略版本控制。
- `research/energy-model/raw` 是冻结研究输入，`outputs` 包含模型权重和可复现实验结果。
- `artifacts` 是展示或核验产物，不应被业务代码当作运行输入。

## 本次清理

已删除不再被当前运行链引用的 V2 研究目录、早期基线/数据核验副本、旧产品空壳目录、失效的一次性采集/初始化/旧报告脚本、重复测试日志和 `__pycache__`。V3 仍使用的 `data_model.py` 与 `case_spec.json` 已先迁入 `research/energy-model`，因此当前计算链不再依赖中文历史目录。

`Dataset` 中与 `Script/docs` 内容完全相同的两份风云说明已去重，规范文档以 `Script/africast-energy-platform/docs` 为准。
