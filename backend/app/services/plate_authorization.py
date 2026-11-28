"""图版授权单模块服务：列表/导出/详情复用通用骨架，登记与动作转到许可领域服务。"""
from __future__ import annotations

from typing import Any

from app.services import plate_licensing
from app.services.base import BaseModuleService


class PlateAuthorizationService(BaseModuleService):
    MODULE = "plate_authorization"
    ENTITY = "图版授权单"
    OPERATION_TERM = "受理图版授权"
    LIST_FIELDS = [
        "出版物名称", "素材编号", "素材名称", "编辑", "申请份数", "实际用途",
        "图版权限", "许可版本", "可领份数", "放行状态", "放行凭证号", "清单批次", "不可放行原因",
        "备注说明",
    ]
    REQUIRED_FIELDS = ["出版物名称", "素材编号", "编辑", "申请份数"]
    STATUS_ORDER = ["待领图", "已领图", "不可领", "已撤回"]
    ACTION_RULES = {"撤回办单": "已撤回", "重新核验": "待领图"}
    NEGATIVE_ACTIONS = ["不可领"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        result = plate_licensing.submit_authorization(values)
        return result.get("entry"), result.get("missing", [])

    def create_result(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str]:
        result = plate_licensing.submit_authorization(values)
        return result.get("entry"), result.get("missing", []), result.get("message", "")

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "撤回办单":
            order = plate_licensing.find_order(entry_id, None)
            if order is None:
                return None, f"图版授权单 {entry_id} 不存在或已归档"
            if order.get("status") == "已领图":
                return None, "已领图的图版授权单不能撤回"
            if order.get("status") == "已撤回":
                return None, "该图版授权单已撤回"
            order["status"] = "已撤回"
            order["pending"] = False
            order["放行状态"] = "已撤销"
            if order.get("放行凭证"):
                order["放行凭证"]["状态"] = "已失效"
                order["放行凭证"]["失效原因"] = "办单已撤回"
            return order, "图版授权单已撤回"
        if action == "重新核验":
            result = plate_licensing.revalidate_order(entry_id)
            return result.get("entry"), result.get("message", "")
        return None, f"动作「{action}」不属于图版授权单可执行范围"

    def domain_snapshot(self) -> dict[str, Any]:
        rows = plate_licensing.list_authorizations()
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": "图版授权单与印行放行凭证",
            "count": len(rows),
            "by_status": {
                status: sum(1 for row in rows if row.get("status") == status)
                for status in self.STATUS_ORDER
            },
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
