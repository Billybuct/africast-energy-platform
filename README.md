# AfriCast 海岛能源协同调度平台

AfriCast 是面向海岛微电网运行人员的历史参考与仿真验证系统。它将气象预测转换为未来 48 小时的光伏、储能、柴油机和可调水处理负荷计划，并提供方案比较、结构化复核、来源追踪和中英文报告。

当前案例以塞舌尔普拉兰参考设施为背景，参数属于研究假设，不是东极现场实测值；系统不连接或控制真实设备。迁移到东极海岛前，仍需补齐真实设备参数、负荷分级、燃油约束、海缆失电边界和现场验证数据。

## 核心数据流

```text
气象与历史样本
      ↓
research/energy-model  预测 + 48 h MILP 调度
      ↓ JSON 子进程边界
backend/server         API、记录、复核、知识图谱、报告
      ↓ HTTP
frontend/static        五区工作台与双语界面
```

主要能力：

- 使用 GFS、本地订正、持久性、机器学习及实验性风云融合方法生成光伏预测。
- 在功率平衡、SOC、柴油机启停、水处理任务和期末 SOC 等约束下计算 48 小时计划。
- 对多个方案作同条件比较，并保留输入、模型、来源和设施配置快照。
- 完成输入、数值和现场证据三层复核，生成中英文交接报告。
- 通过知识图谱和受控工具解释参数、备用时长、数据来源和复核规则。

## 快速启动

要求 Windows 与 Python 3.12 或 3.13。首次安装需要网络：

```powershell
Set-Location .\Script\africast-energy-platform
.\setup.cmd
.\start-system.cmd
```

脚本会在首次运行时自动创建环境、安装依赖，并在服务就绪后打开浏览器。后续也可继续使用兼容入口 `start.cmd`。如端口占用：

```powershell
.\.venv\Scripts\python.exe launch.py --port 8001
```

## 测试

```powershell
$env:PYTHONPATH = (Resolve-Path .\backend).Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

Get-ChildItem .\tests\test_*.cjs | ForEach-Object { node $_.FullName }
```

风云验证工具使用独立测试集：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tools\fengyun_validation\tests -t . -v
```

## 命名规范

- 目录、文档和部署资源：英文 `kebab-case`。
- Python 模块、测试和数据处理脚本：PEP 8 `snake_case`。
- Python 类：`PascalCase`；函数和变量：`snake_case`。
- 外部数据包名、注册表字段和已发布校验文件名保持原名，避免破坏追溯链。

## 文档入口

- [项目目录说明](PROJECT_STRUCTURE.md)
- [风云接入说明](docs/fengyun-integration.md)
- [风云验证指南](docs/fengyun-validation-guide.md)
- [真实风云数据核验](docs/real-fengyun-data-check.md)
- [V3 API 合约](docs/v3-api-contract.md)
- [V3 运维说明](docs/v3-operations.md)
- [当前限制](docs/upgrade-2-remaining-issues.md)

数据清单和下载说明位于同级工作区的 [`Dataset`](../../Dataset/README.md)。
