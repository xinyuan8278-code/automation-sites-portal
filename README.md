# 自动化站点总览（GitHub Pages 迁移版）

源站：http://101.96.243.251/share/20261013131736-9eae720713c1/
本站：https://xinyuan8278-code.github.io/automation-sites-portal/

## 结构（与源站逐字节一致）

- `index.html`：总览页（30 个站点、KPI、筛选、检索、隐藏/显示访问密码等全部内联逻辑，未作任何修改）
- `js/gate.js`：访问密码门禁（IP 绑定 + 30 天授权 + 5 次错误锁 30 分钟，未作任何修改）

## 更新方式

`sync-from-origin.yml` 每小时 32 分（源站每小时 25 分重建）自动回拉 `index.html` 与 `js/gate.js`，
校验通过且内容有变化时提交，GitHub Pages 随后自动发布。也可在 Actions 页手动触发 `workflow_dispatch`。

迁移只搬运静态产物，不复制 `build_site_portal.py`；若要改总览内容/结构，仍改源站脚本。
