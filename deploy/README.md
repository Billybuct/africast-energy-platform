# 海岛能源访问与部署

## 本地与临时展示

应用监听127.0.0.1:8000，首页为海岛能源工作台。

启动后可执行`./deploy/Start-SharedAccess.ps1`启动认证网关和临时隧道。脚本输出访客与团队口令。访客可计算、问答和配置个人模型，保存复核需要团队身份。模型调用使用个人会话密钥。

外部访问链路为HTTPS地址、认证网关8010、应用8000。原始应用保持回环监听。临时地址依赖本机与隧道进程持续运行。

临时公网隧道还需要外部下载的 Cloudflare Tunnel 客户端。安装位置、下载入口和启动前检查见 [`CLOUDFLARED_SETUP.md`](CLOUDFLARED_SETUP.md)。普通本地网页运行不依赖该程序。

## 服务器准备

能源计算依赖 `research/energy-model` 和独立 Python 环境。迁移须共同提供研究代码、资料、权重、`data_model.py`、设施配置及目标系统的 Python 依赖。

Docker 配置作为应用与网关模板。`AFRICAST_ENERGY_HOST_ROOT` 挂载包含 `energy-model` 的完整 `research` 目录。`AFRICAST_ENERGY_CONTAINER_PYTHON` 指定容器内具备研究依赖的 Python。Windows 虚拟环境需要在目标系统重建。

配置域名及两组独立且不少于16位的口令，检查能源就绪状态，再验收预测、问答、复核、权限及异常恢复。当前尚未完成独立能源运行包和Linux整体验收。

## 备份

执行`python -m server.backup --destination <项目外的新目录>`备份SQLite与JSON。研究资料与权重另行备份，多库一致恢复点需暂停写入。
