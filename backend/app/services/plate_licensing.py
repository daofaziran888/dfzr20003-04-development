"""图版授权与印刷放行领域服务。

围绕「出版成果 → 素材公开许可 → 图版授权单 → 印行放行凭证 → 印刷用图清单
→ 数字化领图」这条链路维护状态。所有判断都在本模块内完成，路由层只负责
转交参数。

关键约束：
* 放行凭证只能覆盖权利人当前许可明确允许的图录、册数和用途；
* 只准馆内阅览的底图不出具印行放行凭证；
* 同一许可版本下，所有待领/已领图版合计不得超过许可册数；
* 已下发的印刷用图清单按批次冻结，补发只新增批次，不改写旧批次；
* 每次办单都留下「办单依据」快照，换图重提后仍可回查。
"""
from __future__ import annotations

import copy
import threading
from datetime import datetime
from typing import Any

from app.store import store

_LOCK = threading.RLock()
_SEQ = 0

# ── 基础资料 ────────────────────────────────────────────────────

_MATERIAL_SEED: list[dict[str, Any]] = [
    {
        "素材编号": "MAT-001",
        "素材名称": "青瓷纹样",
        "权利人": "龙泉青瓷博物馆",
        "素材类型": "纹样底图",
        "馆藏编号": "GZ-001",
        "备注说明": "首印图录常用底图，许可按图录与册数分别约定",
    },
    {
        "素材编号": "MAT-002",
        "素材名称": "竹编纹样",
        "权利人": "东阳竹编合作社",
        "素材类型": "纹样底图",
        "馆藏编号": "GZ-002",
        "备注说明": "可用于多本图录，按许可册数控制送印总量",
    },
    {
        "素材编号": "MAT-003",
        "素材名称": "馆藏拓片",
        "权利人": "市非遗保护中心",
        "素材类型": "馆藏扫描件",
        "馆藏编号": "GZ-003",
        "备注说明": "仅限馆内阅览，不得进入印厂可打开的图版",
    },
    {
        "素材编号": "MAT-004",
        "素材名称": "刺绣底样",
        "权利人": "苏绣研究所",
        "素材类型": "纹样底图",
        "馆藏编号": "GZ-004",
        "备注说明": "许可覆盖全部图录，按册数控制",
    },
]

_LICENSE_SEED: list[dict[str, Any]] = [
    {
        "素材编号": "MAT-001",
        "许可版本": "L1",
        "许可范围": "印行",
        "可印册数": 200,
        "适用图录": ["青瓷集"],
        "盖章文件": "XK-2026-001",
        "状态": "有效",
        "生效时间": "2026-09-01 09:00:00",
        "备注": "权利人盖章许可：青瓷集首印 200 册",
    },
    {
        "素材编号": "MAT-002",
        "许可版本": "L1",
        "许可范围": "印行",
        "可印册数": 200,
        "适用图录": ["竹编图谱"],
        "盖章文件": "XK-2026-002",
        "状态": "有效",
        "生效时间": "2026-09-02 09:00:00",
        "备注": "权利人盖章许可：竹编图谱 200 册",
    },
    {
        "素材编号": "MAT-003",
        "许可版本": "L1",
        "许可范围": "馆内阅览",
        "可印册数": 0,
        "适用图录": [],
        "盖章文件": "XK-2026-003",
        "状态": "有效",
        "生效时间": "2026-09-03 09:00:00",
        "备注": "只准馆内阅览，不签发印行凭证",
    },
    {
        "素材编号": "MAT-004",
        "许可版本": "L1",
        "许可范围": "印行",
        "可印册数": 500,
        "适用图录": ["*"],
        "盖章文件": "XK-2026-004",
        "状态": "有效",
        "生效时间": "2026-09-04 09:00:00",
        "备注": "许可覆盖全部图录，累计不超过 500 册",
    },
]

_PERMISSION_SEED: list[dict[str, Any]] = [
    {
        "编辑": "陈编辑",
        "素材编号": "MAT-001",
        "图录": "青瓷集",
        "可领份数": 180,
        "图版权限": ["印行"],
        "状态": "有效",
    },
    {
        "编辑": "李编辑",
        "素材编号": "MAT-001",
        "图录": "青瓷续编",
        "可领份数": 120,
        "图版权限": ["印行"],
        "状态": "有效",
    },
    {
        "编辑": "陈编辑",
        "素材编号": "MAT-002",
        "图录": "竹编图谱",
        "可领份数": 180,
        "图版权限": ["印行"],
        "状态": "有效",
    },
    {
        "编辑": "李编辑",
        "素材编号": "MAT-002",
        "图录": "竹编图谱",
        "可领份数": 120,
        "图版权限": ["印行"],
        "状态": "有效",
    },
    {
        "编辑": "陈编辑",
        "素材编号": "MAT-003",
        "图录": "*",
        "可领份数": 5,
        "图版权限": ["馆内阅览"],
        "状态": "有效",
    },
    {
        "编辑": "陈编辑",
        "素材编号": "MAT-004",
        "图录": "*",
        "可领份数": 100,
        "图版权限": ["印行"],
        "状态": "有效",
    },
    {
        "编辑": "王编辑",
        "素材编号": "MAT-004",
        "图录": "*",
        "可领份数": 60,
        "图版权限": ["印行"],
        "状态": "有效",
    },
]

_MATERIALS: dict[str, dict[str, Any]] = {}
_LICENSES: dict[str, list[dict[str, Any]]] = {}
_PERMISSIONS: list[dict[str, Any]] = []
_MANIFESTS: dict[str, dict[str, Any]] = {}


def _init_domain() -> None:
    """装载素材、许可与编辑权限的基础资料（不动业务办单）。"""
    global _MATERIALS, _LICENSES, _PERMISSIONS, _MANIFESTS, _SEQ
    _MATERIALS = {row["素材编号"]: copy.deepcopy(row) for row in _MATERIAL_SEED}
    _LICENSES = {}
    for row in _LICENSE_SEED:
        _LICENSES.setdefault(row["素材编号"], []).append(copy.deepcopy(row))
    _PERMISSIONS = copy.deepcopy(_PERMISSION_SEED)
    _MANIFESTS = {}
    _SEQ = 0


def reset_domain_state() -> None:
    """重置图版授权相关内存数据（测试与本地演示可重复执行）。"""
    with _LOCK:
        _init_domain()
        store.rows("plate_authorization").clear()
        # 清掉本领域交付时写入的数字化采集记录，保留模块自带样例。
        digitization = store.rows("digitization")
        digitization[:] = [
            row for row in digitization
            if not str(row.get("登记编号", "")).startswith("LG-")
            and not row.get("关联受理号")
        ]


# ── 通用小工具 ──────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_number(prefix: str) -> str:
    global _SEQ
    _SEQ += 1
    return f"{prefix}-{datetime.now():%Y%m%d}-{_SEQ:04d}"


def _pick(values: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in values and values[key] not in (None, ""):
            return values[key]
    return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).replace("，", ",").split(",") if part.strip()]


def _public_license(row: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(row)


def _material(material_no: str | None) -> dict[str, Any] | None:
    return _MATERIALS.get(str(material_no or ""))


def _current_license(material_no: str) -> dict[str, Any] | None:
    for row in reversed(_LICENSES.get(material_no, [])):
        if row.get("状态") == "有效":
            return row
    return None


def _license_by_version(material_no: str, version: str | None) -> dict[str, Any] | None:
    for row in _LICENSES.get(material_no, []):
        if row.get("许可版本") == version:
            return row
    return None


def _catalog_matches(license_row: dict[str, Any] | None, catalog: str) -> bool:
    if license_row is None:
        return False
    catalogs = license_row.get("适用图录") or []
    return "*" in catalogs or catalog in catalogs


def _permission(editor: str, material_no: str) -> dict[str, Any] | None:
    for row in _PERMISSIONS:
        if row.get("状态") != "有效":
            continue
        if row.get("编辑") != editor:
            continue
        if row.get("素材编号") not in (material_no, "*"):
            continue
        return row
    return None


def _permission_covers(permission: dict[str, Any] | None, catalog: str, copies: int, rights: str) -> tuple[bool, str]:
    if permission is None:
        return False, "编辑没有该素材的使用权限"
    allowed_catalogs = _as_list(permission.get("图录"))
    if allowed_catalogs and "*" not in allowed_catalogs and catalog not in allowed_catalogs:
        return False, f"编辑使用权限未覆盖图录《{catalog}》"
    rights_allowed = _as_list(permission.get("图版权限"))
    if rights_allowed and rights not in rights_allowed:
        return False, f"编辑使用权限不含「{rights}」"
    limit = _as_int(permission.get("可领份数"))
    if limit and copies > limit:
        return False, f"申请份数 {copies} 超出编辑使用权限 {limit} 册"
    return True, ""


def _committed(material_no: str, version: str, exclude_id: int | None = None) -> int:
    """同一许可版本下已占用的送印份数。

    待领图与已领图的办单直接占用额度；曾经出具过放行凭证、但目前被标为
    「不可领」的办单也继续占位——许可一旦更正，它可能恢复领图，不能把同一
    份许可重复切分。受理时就被拒绝、从未出具凭证的办单不占额。
    """
    total = 0
    for row in store.rows("plate_authorization"):
        if int(row.get("id", 0)) == int(exclude_id or 0):
            continue
        if row.get("素材编号") != material_no:
            continue
        if row.get("许可版本") != version:
            continue
        holds = row.get("status") in ("待领图", "已领图") or (
            row.get("status") == "不可领" and row.get("放行凭证号")
        )
        if holds:
            total += _as_int(row.get("申请份数"))
    return total


def _delivered(material_no: str, version: str) -> int:
    total = 0
    for row in store.rows("plate_authorization"):
        if row.get("素材编号") != material_no or row.get("许可版本") != version:
            continue
        if row.get("status") == "已领图":
            total += _as_int(row.get("实领份数") or row.get("申请份数"))
    return total


def _delivered_by_editor(editor: str, material_no: str) -> int:
    total = 0
    for row in store.rows("plate_authorization"):
        if row.get("素材编号") != material_no or row.get("编辑") != editor:
            continue
        if row.get("status") == "已领图":
            total += _as_int(row.get("实领份数") or row.get("申请份数"))
    return total


def _committed_by_editor(editor: str, material_no: str, exclude_id: int | None = None) -> int:
    total = 0
    for row in store.rows("plate_authorization"):
        if int(row.get("id", 0)) == int(exclude_id or 0):
            continue
        if row.get("素材编号") != material_no or row.get("编辑") != editor:
            continue
        holds = row.get("status") in ("待领图", "已领图") or (
            row.get("status") == "不可领" and row.get("放行凭证号")
        )
        if holds:
            total += _as_int(row.get("申请份数"))
    return total


# ── 许可校验 ────────────────────────────────────────────────────

def _validate(
    *,
    material_no: str,
    catalog: str,
    copies: int,
    editor: str,
    rights: str,
    exclude_order_id: int | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """按当前有效许可与编辑权限校验一次领图/付印申请。"""
    material = _material(material_no)
    license_row = _current_license(material_no)
    permission = _permission(editor, material_no)
    basis: dict[str, Any] = {
        "素材编号": material_no,
        "素材名称": (material or {}).get("素材名称", ""),
        "图录": catalog,
        "申请份数": copies,
        "编辑": editor,
        "图版权限": rights,
        "许可版本": (license_row or {}).get("许可版本"),
        "许可范围": (license_row or {}).get("许可范围"),
        "许可册数": (license_row or {}).get("可印册数"),
        "适用图录": copy.deepcopy((license_row or {}).get("适用图录") or []),
        "盖章文件": (license_row or {}).get("盖章文件"),
        "编辑权限": copy.deepcopy(permission) if permission else None,
        "校验时间": _now(),
    }

    if material is None:
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = f"素材 {material_no} 不存在"
        return False, basis["不可放行原因"], basis

    if copies <= 0:
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = "申请份数必须大于 0"
        return False, basis["不可放行原因"], basis

    if license_row is None:
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = "素材当前没有有效许可"
        return False, basis["不可放行原因"], basis

    if rights == "印行" and license_row.get("许可范围") == "馆内阅览":
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = "只准馆内阅览的底图不能进入印厂能打开的图版"
        return False, basis["不可放行原因"], basis

    permission_ok, permission_reason = _permission_covers(permission, catalog, copies, rights)
    if not permission_ok:
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = permission_reason
        return False, permission_reason, basis

    if rights == "印行" and not _catalog_matches(license_row, catalog):
        basis["校验结果"] = "不可放行"
        basis["不可放行原因"] = f"当前许可未覆盖图录《{catalog}》"
        return False, basis["不可放行原因"], basis

    permission_limit = _as_int((permission or {}).get("可领份数"))
    already = _delivered_by_editor(editor, material_no)
    basis["编辑已领份数"] = already
    basis["编辑剩余可领份数"] = max(permission_limit - already, 0) if permission_limit else None

    if rights == "印行":
        cap = _as_int(license_row.get("可印册数"))
        used = _committed(material_no, license_row["许可版本"], exclude_order_id)
        remaining = max(cap - used, 0)
        basis["已占用份数"] = used
        basis["剩余许可份数"] = remaining
        if cap and copies > remaining:
            basis["校验结果"] = "不可放行"
            basis["不可放行原因"] = f"超出许可剩余 {remaining} 册（许可共 {cap} 册）"
            return False, basis["不可放行原因"], basis
    else:
        # 馆内阅览等非印行用途不受可印册数约束，按编辑阅览权限控制。
        basis["已占用份数"] = 0
        basis["剩余许可份数"] = None

    basis["校验结果"] = "可放行"
    return True, "", basis


# ── 清单与凭证 ──────────────────────────────────────────────────

def _issue_manifest(order: dict[str, Any], license_row: dict[str, Any], copies: int) -> str:
    batch = _next_number("QD")
    manifest = {
        "批次号": batch,
        "受理号": order["受理号"],
        "素材编号": order["素材编号"],
        "素材名称": order["素材名称"],
        "许可版本": license_row.get("许可版本"),
        "图版权限": order.get("图版权限", "印行"),
        "核准份数": copies,
        "实际用途": order.get("实际用途", ""),
        "清单版本": len(order.get("清单批次列表") or []) + 1,
        "状态": "已下发",
        "下发时间": _now(),
        "明细": [
            {
                "素材编号": order["素材编号"],
                "素材名称": order["素材名称"],
                "许可版本": license_row.get("许可版本"),
                "许可范围": license_row.get("许可范围"),
                "适用图录": copy.deepcopy(license_row.get("适用图录") or []),
                "份数": copies,
                "实际用途": order.get("实际用途", ""),
                "图版权限": order.get("图版权限", "印行"),
            }
        ],
    }
    _MANIFESTS[batch] = manifest
    order.setdefault("清单批次列表", []).append(batch)
    order["清单批次"] = batch
    return batch


def _issue_credential(order: dict[str, Any], license_row: dict[str, Any], copies: int) -> dict[str, Any]:
    return {
        "凭证号": _next_number("FX"),
        "受理号": order["受理号"],
        "素材编号": order["素材编号"],
        "素材名称": order["素材名称"],
        "许可版本": license_row.get("许可版本"),
        "许可范围": license_row.get("许可范围"),
        "适用图录": copy.deepcopy(license_row.get("适用图录") or []),
        "核准份数": copies,
        "图版权限": order.get("图版权限", "印行"),
        "实际用途": order.get("实际用途", ""),
        "盖章文件": license_row.get("盖章文件"),
        "签发时间": _now(),
        "状态": "有效",
    }


def _refresh_release(order: dict[str, Any], license_row: dict[str, Any], copies: int) -> None:
    credential = _issue_credential(order, license_row, copies)
    order["放行凭证"] = credential
    order["放行凭证号"] = credential["凭证号"]
    order["许可版本"] = license_row.get("许可版本")
    order["放行状态"] = "已放行"
    batch = _issue_manifest(order, license_row, copies)
    order["清单批次"] = batch


# ── 对外：素材与许可 ────────────────────────────────────────────

def list_materials(
    keyword: str | None = None,
    scope: str | None = None,
    editor: str | None = None,
) -> list[dict[str, Any]]:
    result = []
    for material_no, material in _MATERIALS.items():
        license_row = _current_license(material_no)
        if scope and (license_row or {}).get("许可范围") != scope:
            continue
        if keyword:
            haystack = f"{material_no}{material.get('素材名称', '')}{material.get('权利人', '')}"
            if keyword not in haystack:
                continue
        item = copy.deepcopy(material)
        item["当前许可"] = _public_license(license_row) if license_row else None
        if license_row:
            cap = _as_int(license_row.get("可印册数"))
            used = _committed(material_no, license_row["许可版本"])
            item["已占用份数"] = used
            item["剩余可印册数"] = max(cap - used, 0)
            item["可否印行"] = license_row.get("许可范围") != "馆内阅览"
        else:
            item["已占用份数"] = 0
            item["剩余可印册数"] = 0
            item["可否印行"] = False
        if editor:
            permission = _permission(editor, material_no)
            limit = _as_int((permission or {}).get("可领份数"))
            already = _delivered_by_editor(editor, material_no)
            item["编辑可领份数"] = max(limit - already, 0) if limit else None
            item["编辑图版权限"] = _as_list((permission or {}).get("图版权限"))
        result.append(item)
    return result


def material_detail(material_no: str) -> dict[str, Any] | None:
    material = _material(material_no)
    if material is None:
        return None
    detail = copy.deepcopy(material)
    detail["许可历史"] = copy.deepcopy(_LICENSES.get(material_no, []))
    detail["当前许可"] = _public_license(_current_license(material_no)) if _current_license(material_no) else None
    detail["编辑权限"] = copy.deepcopy(
        [row for row in _PERMISSIONS if row.get("素材编号") == material_no]
    )
    return detail


def correct_license(material_no: str, values: dict[str, Any]) -> dict[str, Any]:
    """登记权利人盖章的许可更正，生成新版本并重新核验未领图办单。"""
    with _LOCK:
        material = _material(material_no)
        if material is None:
            return {"ok": False, "message": f"素材 {material_no} 不存在"}
        scope = str(_pick(values, "许可范围", "scope", default="印行"))
        if scope not in ("印行", "馆内阅览"):
            return {"ok": False, "message": "许可范围只能是「印行」或「馆内阅览」"}
        cap = _as_int(_pick(values, "可印册数", "copies", "册数", default=0))
        if cap < 0:
            return {"ok": False, "message": "可印册数不能为负数"}
        catalogs = _as_list(_pick(values, "适用图录", "图录", "catalogs", default=[]))
        if scope == "馆内阅览":
            cap = 0
        old = _current_license(material_no)
        version = f"L{len(_LICENSES.get(material_no, [])) + 1}"
        if old is not None:
            old["状态"] = "已更正"
            old["更正时间"] = _now()
        new_row = {
            "素材编号": material_no,
            "许可版本": version,
            "许可范围": scope,
            "可印册数": cap,
            "适用图录": catalogs,
            "盖章文件": str(_pick(values, "盖章文件", "文件编号", default=f"XK-{version}-{material_no}")),
            "状态": "有效",
            "生效时间": str(_pick(values, "生效时间", default=_now())),
            "备注": str(_pick(values, "备注", "备注说明", default="权利人盖章的许可更正")),
            "更正自": old.get("许可版本") if old else None,
        }
        _LICENSES.setdefault(material_no, []).append(new_row)

        affected: list[dict[str, Any]] = []
        for order in store.rows("plate_authorization"):
            if order.get("素材编号") != material_no or order.get("status") != "待领图":
                continue
            ok, reason, basis = _validate(
                material_no=material_no,
                catalog=order.get("出版物名称", ""),
                copies=_as_int(order.get("申请份数")),
                editor=order.get("编辑", ""),
                rights=order.get("图版权限", "印行"),
                exclude_order_id=int(order.get("id", 0)),
            )
            order.setdefault("办单依据", {})["后续许可更正"] = {
                "更正版本": version,
                "更正时间": _now(),
                "校验结果": basis.get("校验结果"),
                "不可放行原因": basis.get("不可放行原因", ""),
                "原清单批次": order.get("清单批次"),
            }
            if ok:
                _refresh_release(order, new_row, _as_int(order.get("申请份数")))
                affected.append({"受理号": order["受理号"], "结果": "可按新许可继续领图", "新版": version})
            else:
                order["status"] = "不可领"
                order["pending"] = False
                order["abnormal"] = True
                order["放行状态"] = "已失效"
                order["不可放行原因"] = f"许可更正后不可领：{reason}"
                if order.get("放行凭证"):
                    order["放行凭证"]["状态"] = "已失效"
                    order["放行凭证"]["失效原因"] = order["不可放行原因"]
                affected.append({"受理号": order["受理号"], "结果": "不可领", "原因": reason})
        return {
            "ok": True,
            "message": f"素材 {material_no} 许可已更正为 {version}",
            "素材编号": material_no,
            "新版本": copy.deepcopy(new_row),
            "旧版本": copy.deepcopy(old) if old else None,
            "受影响办单": affected,
        }


# ── 对外：图版授权单 ────────────────────────────────────────────

def _resolve_catalog(values: dict[str, Any]) -> tuple[int | None, str]:
    publication_id = _pick(values, "出版物ID", "publication_id", "出版物id")
    catalog = str(_pick(values, "出版物名称", "图录名称", "catalog", default="")).strip()
    if publication_id not in (None, ""):
        row = store.find("publication", _as_int(publication_id))
        if row is not None:
            return int(row["id"]), str(row.get("出版物名称", catalog))
        return _as_int(publication_id), catalog
    if catalog:
        for row in store.rows("publication"):
            if str(row.get("出版物名称", "")) == catalog:
                return int(row.get("id", 0)), catalog
    return None, catalog


def _find_previous(values: dict[str, Any], publication_id: int | None) -> dict[str, Any] | None:
    """从提报内容里找被替换的前一次办单：受理号、办单 ID 或同一图录下未领图的办单。"""
    acceptance = str(_pick(values, "前次受理号", "替换受理号", "previous_acceptance_no", default="")).strip()
    if acceptance:
        return find_order(None, acceptance)
    previous_id = _pick(values, "前次办单ID", "替换办单ID", "previous_order_id")
    if previous_id not in (None, ""):
        return find_order(_as_int(previous_id), None)
    # 未显式指定时，只把「同一编辑、同一图录、同一素材」尚未领图的办单视为重提；
    # 同一图录下不同素材的办单是并行的用图需求，不能互相顶替。
    editor = str(_pick(values, "编辑", "编者", "editor", default="")).strip()
    material_no = str(_pick(values, "素材编号", "material_no", default="")).strip()
    if not material_no:
        return None
    candidates = [
        row for row in store.rows("plate_authorization")
        if row.get("status") == "待领图"
        and row.get("出版物名称") == str(_pick(values, "出版物名称", "图录名称", "catalog", default=""))
        and row.get("编辑") == editor
        and row.get("素材编号") == material_no
        and (publication_id is None or _as_int(row.get("出版物ID")) == int(publication_id))
    ]
    return candidates[-1] if candidates else None


def submit_authorization(values: dict[str, Any]) -> dict[str, Any]:
    """登记图版授权单：分配受理号，按当前许可决定是否放行。

    若指定（或命中）同一图录下尚未领图的前一次办单，则本次作为换图重提：
    前一次办单转为「已替换」，其办单依据与清单原样保留，供后续核对。
    """
    with _LOCK:
        publication_id, catalog = _resolve_catalog(values)
        material_no = str(_pick(values, "素材编号", "material_no", default="")).strip()
        editor = str(_pick(values, "编辑", "编者", "editor", default="")).strip()
        rights = str(_pick(values, "图版权限", "rights", default="印行")).strip() or "印行"
        copies = _as_int(_pick(values, "申请份数", "份数", "copies", default=0))
        purpose = str(_pick(values, "实际用途", "用途", "purpose", default="")).strip()

        missing = []
        if not catalog:
            missing.append("出版物名称")
        if not material_no:
            missing.append("素材编号")
        if not editor:
            missing.append("编辑")
        if copies <= 0:
            missing.append("申请份数")
        if missing:
            return {"ok": False, "missing": missing, "message": f"缺少必填字段：{'、'.join(missing)}", "entry": None}

        material = _material(material_no)
        material_name = (material or {}).get("素材名称", "")
        if not purpose:
            purpose = f"《{catalog}》付印"

        previous = _find_previous(values, publication_id)
        if previous is not None and previous.get("status") == "已领图":
            return {
                "ok": False,
                "message": f"前一次办单 {previous.get('受理号')} 已领图，不能换图重提",
                "entry": None,
            }

        ok, reason, basis = _validate(
            material_no=material_no,
            catalog=catalog,
            copies=copies,
            editor=editor,
            rights=rights,
        )

        rows = store.rows("plate_authorization")
        order_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        acceptance_no = _next_number("SL")
        order: dict[str, Any] = {
            "id": order_id,
            "受理号": acceptance_no,
            "出版物ID": publication_id,
            "出版物名称": catalog,
            "素材编号": material_no,
            "素材名称": material_name,
            "编辑": editor,
            "申请份数": copies,
            "实际用途": purpose,
            "图版权限": rights,
            "许可版本": basis.get("许可版本"),
            "可领份数": (
                min(
                    value for value in (
                        basis.get("剩余许可份数"), basis.get("编辑剩余可领份数")
                    ) if value is not None
                ) if ok else 0
            ),
            "放行状态": "已放行" if ok else "不可放行",
            "放行凭证号": None,
            "清单批次": None,
            "清单批次列表": [],
            "不可放行原因": "" if ok else reason,
            "status": "待领图" if ok else "不可领",
            "pending": ok,
            "abnormal": not ok,
            "备注说明": str(_pick(values, "备注说明", "备注", default="")),
            "办单依据": basis,
            "办单依据历史": [],
            "放行凭证": None,
            "创建时间": _now(),
            "前次受理号": previous.get("受理号") if previous else None,
            "前次办单依据": copy.deepcopy(previous.get("办单依据")) if previous else None,
            "前次清单": manifest_history(int(previous.get("id", 0))) if previous else [],
        }
        if previous is not None and ok:
            previous["status"] = "已替换"
            previous["pending"] = False
            previous["放行状态"] = "已替换"
            previous["后续受理号"] = acceptance_no
            previous.setdefault("办单依据历史", []).append(copy.deepcopy(previous.get("办单依据")))
            if previous.get("放行凭证"):
                previous["放行凭证"]["状态"] = "已失效"
                previous["放行凭证"]["失效原因"] = f"换图重提，后续办单 {acceptance_no}"
        if ok:
            license_row = _current_license(material_no)
            _refresh_release(order, license_row, copies)
        rows.append(order)
        message = (
            f"图版授权单已受理，受理号 {acceptance_no}"
            if ok
            else f"图版授权单已受理（受理号 {acceptance_no}），但不可领：{reason}"
        )
        if previous is not None and ok:
            message += f"；已替换前一次办单 {previous.get('受理号')}，其办单依据可继续回查"
        license_left = basis.get("剩余许可份数")
        editor_left = basis.get("编辑剩余可领份数")
        available = [
            value for value in (license_left, editor_left) if value is not None
        ]
        return {
            "ok": ok,
            "message": message,
            "entry": order,
            "受理号": acceptance_no,
            "可领份数": min(available) if available else copies,
            "编辑剩余可领份数": editor_left,
            "许可剩余份数": license_left,
            "放行凭证": copy.deepcopy(order.get("放行凭证")),
            "清单批次": order.get("清单批次"),
            "办单依据": copy.deepcopy(order.get("办单依据")),
            "前次受理号": order.get("前次受理号"),
        }


def list_authorizations(
    *,
    catalog: str | None = None,
    editor: str | None = None,
    material_no: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    rows = []
    for row in store.rows("plate_authorization"):
        if catalog and str(row.get("出版物名称", "")) != catalog:
            continue
        if editor and row.get("编辑") != editor:
            continue
        if material_no and row.get("素材编号") != material_no:
            continue
        if status and row.get("status") != status:
            continue
        rows.append(row)
    return [copy.deepcopy(row) for row in sorted(rows, key=lambda item: int(item.get("id", 0)))]


def authorization_detail(order_id: int) -> dict[str, Any] | None:
    row = store.find("plate_authorization", order_id)
    return copy.deepcopy(row) if row else None


def find_order(order_id: int | None = None, acceptance_no: str | None = None) -> dict[str, Any] | None:
    for row in store.rows("plate_authorization"):
        if order_id is not None and int(row.get("id", 0)) == int(order_id):
            return row
        if acceptance_no and row.get("受理号") == acceptance_no:
            return row
    return None


def manifest_for(order_id: int, batch: str | None = None) -> dict[str, Any] | None:
    order = store.find("plate_authorization", order_id)
    if order is None:
        return None
    batches = list(order.get("清单批次列表") or [])
    if batch:
        if batch not in batches:
            return None
        return copy.deepcopy(_MANIFESTS.get(batch))
    if not batches:
        return None
    return copy.deepcopy(_MANIFESTS.get(batches[-1]))


def manifest_history(order_id: int) -> list[dict[str, Any]]:
    order = store.find("plate_authorization", order_id)
    if order is None:
        return []
    return [copy.deepcopy(_MANIFESTS[batch]) for batch in order.get("清单批次列表") or [] if batch in _MANIFESTS]


def reissue_manifest(order_id: int) -> dict[str, Any]:
    """按当前有效许可补发凭证/清单；旧批次内容保持原样。"""
    with _LOCK:
        order = store.find("plate_authorization", order_id)
        if order is None:
            return {"ok": False, "message": f"图版授权单 {order_id} 不存在"}
        if order.get("status") not in ("待领图", "已领图"):
            return {"ok": False, "message": "只有待领图或已领图的办单可以补发"}
        material_no = order.get("素材编号", "")
        license_row = _current_license(material_no)
        ok, reason, _ = _validate(
            material_no=material_no,
            catalog=order.get("出版物名称", ""),
            copies=_as_int(order.get("申请份数")),
            editor=order.get("编辑", ""),
            rights=order.get("图版权限", "印行"),
            exclude_order_id=int(order.get("id", 0)),
        )
        if not ok or license_row is None:
            return {"ok": False, "message": f"当前许可不能补发：{reason}"}
        original_batch = order.get("清单批次")
        original_manifest = copy.deepcopy(_MANIFESTS.get(original_batch)) if original_batch else None
        _refresh_release(order, license_row, _as_int(order.get("申请份数")))
        return {
            "ok": True,
            "message": "已按当前许可补发凭证与新批次清单，原批次保持原样",
            "受理号": order["受理号"],
            "原批次": original_batch,
            "原清单": original_manifest,
            "新批次": order.get("清单批次"),
            "新清单": copy.deepcopy(_MANIFESTS.get(order.get("清单批次"))),
            "放行凭证": copy.deepcopy(order.get("放行凭证")),
        }


def revalidate_order(order_id: int) -> dict[str, Any]:
    with _LOCK:
        order = store.find("plate_authorization", order_id)
        if order is None:
            return {"ok": False, "message": f"图版授权单 {order_id} 不存在"}
        if order.get("status") == "已领图":
            return {"ok": True, "message": "该办单已领图，无需重新核验", "entry": copy.deepcopy(order)}
        ok, reason, basis = _validate(
            material_no=order.get("素材编号", ""),
            catalog=order.get("出版物名称", ""),
            copies=_as_int(order.get("申请份数")),
            editor=order.get("编辑", ""),
            rights=order.get("图版权限", "印行"),
            exclude_order_id=int(order.get("id", 0)),
        )
        order["办单依据"] = basis
        if not ok:
            order["status"] = "不可领"
            order["pending"] = False
            order["abnormal"] = True
            order["放行状态"] = "不可放行"
            order["不可放行原因"] = reason
            if order.get("放行凭证"):
                order["放行凭证"]["状态"] = "已失效"
            return {"ok": False, "message": f"不可领：{reason}", "entry": copy.deepcopy(order)}
        license_row = _current_license(order.get("素材编号", ""))
        if license_row is not None:
            _refresh_release(order, license_row, _as_int(order.get("申请份数")))
        order["status"] = "待领图"
        order["pending"] = True
        order["abnormal"] = False
        order["不可放行原因"] = ""
        return {"ok": True, "message": "重新核验通过，已按当前许可放行", "entry": copy.deepcopy(order)}


# ── 对外：数字化领图 ────────────────────────────────────────────

def _record_digitization(order: dict[str, Any], copies: int) -> dict[str, Any]:
    rights = order.get("图版权限", "印行")
    is_print = rights == "印行"
    rows = store.rows("digitization")
    entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    record = {
        "id": entry_id,
        "status": "已确认",
        "pending": False,
        "abnormal": False,
        "资源类型": "印刷用图" if is_print else "阅览用图",
        "采集设备": "图档交付系统",
        "分辨率规格": "300dpi" if is_print else "150dpi",
        "存储路径": (
            f"/archive/print/{order['受理号']}/{order['素材编号']}"
            if is_print
            else f"/archive/reading/{order['受理号']}/{order['素材编号']}"
        ),
        "登记编号": _next_number("LG"),
        "负责人": order.get("编辑", ""),
        "生效版本": order.get("许可版本", ""),
        "备注说明": f"按印行放行凭证 {order.get('放行凭证号')} 交付",
        "关联受理号": order.get("受理号"),
        "放行凭证号": order.get("放行凭证号"),
        "素材编号": order.get("素材编号"),
        "素材名称": order.get("素材名称"),
        "实际用途": order.get("实际用途", ""),
        "图版权限": order.get("图版权限", "印行"),
        "领图份数": copies,
        "许可版本": order.get("许可版本"),
        "领图时间": _now(),
    }
    rows.append(record)
    return record


def pickup(
    *,
    order_id: int | None = None,
    acceptance_no: str | None = None,
    editor: str | None = None,
    copies: int | None = None,
) -> dict[str, Any]:
    """数字化采集领图：核对份数、编辑权限和当前许可，越权返回不可领。"""
    with _LOCK:
        order = find_order(order_id, acceptance_no)
        if order is None:
            return {"ok": False, "可领": False, "message": "不可领：未找到对应的图版授权单"}
        requested = _as_int(copies if copies is not None else order.get("申请份数"))
        editor_name = str(editor or order.get("编辑", ""))
        if requested <= 0:
            return {"ok": False, "可领": False, "message": "不可领：领图份数必须大于 0"}
        if order.get("status") == "已领图":
            return {"ok": False, "可领": False, "message": "不可领：该办单已领图"}
        if order.get("图版权限") == "印行" and (
            (_current_license(order.get("素材编号", "")) or {}).get("许可范围") == "馆内阅览"
        ):
            return {
                "ok": False,
                "可领": False,
                "message": "不可领：该底图只准馆内阅览，不能交付印刷用图",
            }
        if order.get("status") == "已撤回":
            return {"ok": False, "可领": False, "message": "不可领：该办单已撤回"}
        if editor_name != order.get("编辑"):
            return {"ok": False, "可领": False, "message": "不可领：领图编辑与办单编辑不一致，无该办单权限"}
        if order.get("status") == "不可领":
            reason = order.get("不可放行原因") or "该办单当前不可领"
            return {"ok": False, "可领": False, "message": f"不可领：{reason}"}
        credential = order.get("放行凭证") or {}
        if not credential or credential.get("状态") != "有效":
            return {"ok": False, "可领": False, "message": "不可领：该办单没有有效的印行放行凭证"}

        ok, reason, basis = _validate(
            material_no=order.get("素材编号", ""),
            catalog=order.get("出版物名称", ""),
            copies=_as_int(order.get("申请份数")),
            editor=order.get("编辑", ""),
            rights=order.get("图版权限", "印行"),
            exclude_order_id=int(order.get("id", 0)),
        )
        order["办单依据"] = basis
        if not ok:
            order["status"] = "不可领"
            order["pending"] = False
            order["abnormal"] = True
            order["放行状态"] = "已失效"
            order["不可放行原因"] = f"领图核验不通过：{reason}"
            if order.get("放行凭证"):
                order["放行凭证"]["状态"] = "已失效"
            return {"ok": False, "可领": False, "message": f"不可领：{reason}", "entry": copy.deepcopy(order)}

        approved = _as_int(order.get("核准份数") or order.get("申请份数"))
        if order.get("放行凭证"):
            approved = _as_int(order["放行凭证"].get("核准份数", approved))
        if requested > approved:
            return {
                "ok": False,
                "可领": False,
                "message": f"不可领：领图份数 {requested} 超出核准份数 {approved}",
                "entry": copy.deepcopy(order),
            }

        license_row = _current_license(order.get("素材编号", ""))
        cap = _as_int((license_row or {}).get("可印册数"))
        if order.get("图版权限") == "印行":
            committed = _committed(
                order.get("素材编号", ""), order.get("许可版本", ""), int(order.get("id", 0)))
            if cap and committed + requested > cap:
                return {
                    "ok": False,
                    "可领": False,
                    "message": f"不可领：超出许可册数，已占用 {committed} 册（含待领），许可共 {cap} 册",
                    "entry": copy.deepcopy(order),
                }

        permission = _permission(editor_name, order.get("素材编号", ""))
        limit = _as_int((permission or {}).get("可领份数"))
        already = _committed_by_editor(
            editor_name, order.get("素材编号", ""), int(order.get("id", 0)))
        if limit and already + requested > limit:
            return {
                "ok": False,
                "可领": False,
                "message": f"不可领：超出编辑使用权限，已占用 {already} 册（含待领），权限 {limit} 册",
                "entry": copy.deepcopy(order),
            }

        order["status"] = "已领图"
        order["pending"] = False
        order["abnormal"] = False
        order["放行状态"] = "已领图"
        order["实领份数"] = requested
        order["领图时间"] = _now()
        order["领图编辑"] = editor_name
        delivery = _record_digitization(order, requested)
        return {
            "ok": True,
            "可领": True,
            "message": f"准予领图 {requested} 册，已按放行凭证交付印刷用图",
            "受理号": order["受理号"],
            "领图单号": delivery["登记编号"],
            "放行凭证号": order.get("放行凭证号"),
            "实际用途": order.get("实际用途", ""),
            "图版权限": order.get("图版权限", "印行"),
            "领图份数": requested,
            "交付记录": copy.deepcopy(delivery),
            "entry": copy.deepcopy(order),
        }


def list_deliveries() -> list[dict[str, Any]]:
    return [
        copy.deepcopy(row) for row in store.rows("digitization")
        if str(row.get("登记编号", "")).startswith("LG-")
    ]


# ── 对外：历史与出版成果核对入口 ────────────────────────────────

def order_history(
    *,
    publication_id: int | None = None,
    catalog: str | None = None,
    editor: str | None = None,
) -> list[dict[str, Any]]:
    rows = []
    for row in store.rows("plate_authorization"):
        if publication_id is not None and _as_int(row.get("出版物ID")) != int(publication_id):
            continue
        if catalog and row.get("出版物名称") != catalog:
            continue
        if editor and row.get("编辑") != editor:
            continue
        item = copy.deepcopy(row)
        item["清单历史"] = manifest_history(int(row.get("id", 0)))
        rows.append(item)
    return sorted(rows, key=lambda item: int(item.get("id", 0)), reverse=True)


def publication_license_check(publication_id: int) -> dict[str, Any] | None:
    publication = store.find("publication", publication_id)
    if publication is None:
        return None
    catalog = str(publication.get("出版物名称", ""))
    items = []
    for material_no, material in _MATERIALS.items():
        license_row = _current_license(material_no)
        cap = _as_int((license_row or {}).get("可印册数"))
        used = _committed(material_no, (license_row or {}).get("许可版本", "")) if license_row else 0
        match = _catalog_matches(license_row, catalog)
        printable = bool(license_row) and license_row.get("许可范围") != "馆内阅览" and match
        items.append({
            "素材编号": material_no,
            "素材名称": material.get("素材名称", ""),
            "权利人": material.get("权利人", ""),
            "许可版本": (license_row or {}).get("许可版本"),
            "许可范围": (license_row or {}).get("许可范围"),
            "可印册数": cap,
            "剩余可印册数": max(cap - used, 0),
            "适用图录": copy.deepcopy((license_row or {}).get("适用图录") or []),
            "图录匹配": match,
            "可否印行": printable,
            "说明": (
                "只准馆内阅览，不能进入印厂图版"
                if license_row and license_row.get("许可范围") == "馆内阅览"
                else ("当前许可未覆盖本图录" if license_row and not match else ("可申请印行放行凭证" if printable else "无有效许可"))
            ),
        })
    authorizations = order_history(publication_id=publication_id)
    ready = any(
        row.get("status") == "待领图"
        and row.get("放行凭证号")
        and row.get("图版权限") == "印行"
        and (row.get("放行凭证") or {}).get("状态") == "有效"
        for row in authorizations
    )
    return {
        "ok": True,
        "publication": copy.deepcopy(publication),
        "items": items,
        "authorizations": authorizations,
        "ready": ready,
    }


def snapshot() -> dict[str, Any]:
    """给测试和总览用的只读快照。"""
    return {
        "materials": list_materials(),
        "authorizations": list_authorizations(),
        "deliveries": list_deliveries(),
        "manifests": copy.deepcopy(_MANIFESTS),
    }


_init_domain()
