# 海岛能源五区工作台实施计划

依据用户已批准的第二轮方案实施。保留原生JavaScript、FastAPI、SQLite与独立能源计算环境。

## 统一约束

历史参考模式持续可见。所有数据来自当前方案或已有研究文件。48小时预测计划与24小时回放分开。风云待核验状态保留。问答和复核绑定所有者、方案与输入指纹。参数变化后暂停旧方案操作。中英切换覆盖新增内容，窄屏无横向页面溢出。

## 任务

- [x] 后端证据与报告。在server/energy_evidence.py读取研究CSV和验证JSON，提供汇总、轨迹与模型质量接口。新增所有者隔离的HTML报告，转义人工内容，支持中英打印。先写test_energy_evidence.py验证汇总、路径校验、缺失文件、报告权限与转义，再实现并执行测试。
- [x] 联动图表。在static/energy-charts.js提供功率、SOC、任务色带与设备协同绘制。输入为当前plan.packet.plan.hourly与选中时段。先写test_energy_charts.cjs验证功率、时间范围、备用计算和差值，再实现。
- [x] 五区界面。重建energy.html与energy.css，新增energy-workspace.js连接既有energy.js。保留个人设置与会话流程。提供默认参考计算、条件抽屉、前后对照、分时图、同条件比较、研究汇总和轨迹、资料来源、模型、复核清单与报告。
- [x] 完整验收。执行全部Python、前端测试，使用浏览器验证五区导航、真实计算、重算、比较、追问、复核、报告、中英与窄屏。保留截图和交付记录。

## 文件边界

后端任务修改energy_api.py，新增energy_evidence.py和energy_report.py及对应测试。图表任务仅负责energy-charts.js及其测试。主任务负责HTML、CSS、energy.js集成、energy-workspace.js和交付说明。
