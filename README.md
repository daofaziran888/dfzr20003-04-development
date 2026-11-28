# 非遗手工艺传承工作台

手工艺传承人、学徒和技艺保护专员共同管理技艺图谱、传承档案与作品认证，确保每一项非遗技艺有完整的师徒传承与作品记录。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 技艺分类 | `craft_category` | 技艺门类 | 门类名称、所属级别、申报批次 |
| 传承人档案 | `artisan` | 传承人 | 姓名、技艺方向、传承谱系 |
| 学徒培养 | `apprentice` | 学徒 | 学徒姓名、拜师日期、学习阶段 |
| 技艺图谱 | `skill_card` | 技艺卡片 | 技艺名称、工艺流程、核心原料 |
| 原材料管理 | `raw_material` | 原料批次 | 原料名称、产地来源、采购日期 |
| 工具器械 | `tooling` | 工具 | 工具名称、制作材质、维护周期 |
| 传习所管理 | `workshop` | 传习所 | 场所名称、所在地区、容纳人数 |
| 培训方案 | `training_plan` | 培训计划 | 课程名称、授课师傅、培训周期 |
| 作品创作 | `creation_work` | 作品 | 作品名称、所用技艺、创作周期 |
| 作品认证 | `authentication` | 认证 | 认证类型、评审专家、认证日期 |
| 展览策划 | `exhibition` | 展览活动 | 展览主题、展出地点、展期起止 |
| 资助经费 | `grant_fund` | 经费申请 | 申请项目、资助来源、获批金额 |
| 田野调查 | `field_survey` | 调查记录 | 调查地点、调查日期、访谈对象 |
| 数字化采集 | `digitization` | 数字资源 | 资源类型、采集设备、分辨率规格 |
| 出版成果 | `publication` | 出版物 | 出版物名称、编著者、出版社 |
| 图版授权单 | `plate_authorization` | 图版授权单 | 出版物名称、素材编号、编辑、申请份数、图版权限、放行凭证号 |
| 知识产权 | `ip_right` | 权属登记 | 权利类型、权利人、登记日期 |
| 传承评估 | `evaluation` | 评估报告 | 评估对象、评估周期、评分结果 |
| 濒危抢救 | `emer_rescue` | 抢救项目 | 濒危等级、抢救方案、实施团队 |

## 图版授权与印行放行

出版成果付印前，编者在「图版授权单」里登记用图范围，系统按素材当前有效许可
核对能否签发与实际用图范围相符的印行放行凭证。相关接口统一挂在
`/api/plate-licensing` 下：

| 接口 | 用途 |
| --- | --- |
| `GET /materials` | 素材台账：当前许可、已占用份数、剩余可印册数，可附编辑个人可领份数 |
| `POST /materials/{素材编号}/license-corrections` | 登记权利人盖章的许可更正，并复核尚未领图的办单 |
| `POST /authorizations` | 登记图版授权单，受理即分配受理号，可放行时出具放行凭证与印行用图清单 |
| `GET /authorizations/{id}` | 办单详情：放行凭证、办单依据、全部清单批次 |
| `GET /authorizations/{id}/manifests` | 已下发的印行用图清单，按批次返回原始内容 |
| `POST /authorizations/{id}/manifests/reissue` | 补发凭证与清单，只新增批次，不改写原批次 |
| `POST /pickup` | 数字化采集领图：核对份数与权限，越权返回不可领 |
| `GET /deliveries` | 印刷用图交付记录：实际用途、图版权限、领图份数 |
| `GET /publications/{id}/license-check` | 出版成果核对入口：逐项列出素材能否取得印行放行凭证 |
| `GET /history` | 办单历史，换图重提后仍可查前一次办单依据 |

业务规则集中 `backend/app/services/plate_licensing.py`：

- 只准馆内阅览的底图不出具印行放行凭证，不能进入印厂能打开的图版；
- 同一许可版本下所有待领/已领办单合计不得超过许可册数，编辑个人另有可领份数上限；
- 许可更正后，原办单的清单批次保持原样，只能补发新批次；
- 换图重提时前一次办单转为「已替换」，其办单依据与清单继续可查。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

领域：应用开发
子方向：web前端
