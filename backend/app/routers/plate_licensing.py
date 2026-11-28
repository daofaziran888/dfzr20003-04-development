"""图版授权与印行放行路由：素材许可、授权单、清单、数字化领图与办单历史。

路径都挂在 /api/plate-licensing 下，注册时必须排在通用资源路由
/api/{module} 之前，否则会被动态路径抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services import plate_licensing

router = APIRouter(prefix="/api/plate-licensing", tags=["图版授权"])


class LicenseCorrectionPayload(BaseModel):
    material_no: str | None = None
    values: dict[str, Any] = {}


class AuthorizationPayload(BaseModel):
    values: dict[str, Any] = {}


class PickupPayload(BaseModel):
    order_id: int | None = None
    acceptance_no: str | None = None
    editor: str | None = None
    copies: int | None = None


def _require_material(material_no: str) -> None:
    if plate_licensing.material_detail(material_no) is None:
        raise HTTPException(status_code=404, detail=f"素材 {material_no} 不存在")


@router.get("/materials")
def list_materials(
    keyword: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    editor: str | None = Query(default=None),
) -> dict[str, Any]:
    """素材台账：带当前许可、已占用份数与剩余可印册数；指定编辑时附个人可领份数。"""
    items = plate_licensing.list_materials(keyword=keyword, scope=scope, editor=editor)
    return {"items": items, "total": len(items)}


@router.get("/materials/{material_no}")
def material_detail(material_no: str) -> dict[str, Any]:
    """素材详情：许可历史、当前许可与编辑图版权限。"""
    detail = plate_licensing.material_detail(material_no)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"素材 {material_no} 不存在")
    return detail


@router.post("/materials/{material_no}/license-corrections")
def correct_license(material_no: str, payload: LicenseCorrectionPayload) -> dict[str, Any]:
    """登记权利人盖章的许可更正，并复核尚未领图的办单。"""
    result = plate_licensing.correct_license(material_no, payload.values)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "许可更正失败"))
    return result


@router.post("/authorizations")
def submit_authorization(payload: AuthorizationPayload) -> dict[str, Any]:
    """登记图版授权单：受理即分配受理号，按当前许可出具放行凭证与清单。"""
    result = plate_licensing.submit_authorization(payload.values)
    if result.get("missing"):
        raise HTTPException(status_code=400, detail=result.get("message"))
    return result


@router.get("/authorizations")
def list_authorizations(
    catalog: str | None = Query(default=None),
    editor: str | None = Query(default=None),
    material_no: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """图版授权单列表，可按图录、编辑、素材和状态筛选。"""
    items = plate_licensing.list_authorizations(
        catalog=catalog, editor=editor, material_no=material_no, status=status)
    return {"items": items, "total": len(items)}


@router.get("/authorizations/{order_id}")
def authorization_detail(order_id: int) -> dict[str, Any]:
    """办单详情：放行凭证、办单依据与全部清单批次。"""
    detail = plate_licensing.authorization_detail(order_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"图版授权单 {order_id} 不存在")
    detail["清单历史"] = plate_licensing.manifest_history(order_id)
    return detail


@router.get("/authorizations/{order_id}/manifests")
def manifest_history(order_id: int, batch: str | None = Query(default=None)) -> dict[str, Any]:
    """已下发的印行用图清单；指定批次时返回该批次原始内容。"""
    if batch:
        manifest = plate_licensing.manifest_for(order_id, batch)
        if manifest is None:
            raise HTTPException(status_code=404, detail="该批次不在本办单的清单范围内")
        return {"item": manifest}
    items = plate_licensing.manifest_history(order_id)
    return {"items": items, "total": len(items)}


@router.post("/authorizations/{order_id}/manifests/reissue")
def reissue_manifest(order_id: int) -> dict[str, Any]:
    """补发放行凭证与清单：只新增批次，不改写已下发批次。"""
    result = plate_licensing.reissue_manifest(order_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("message", "补发失败"))
    return result


@router.post("/authorizations/{order_id}/revalidate")
def revalidate_order(order_id: int) -> dict[str, Any]:
    """按当前许可重新核验办单。"""
    result = plate_licensing.revalidate_order(order_id)
    return result


@router.post("/pickup")
def pickup(payload: PickupPayload) -> dict[str, Any]:
    """数字化采集领图：核对份数与权限，越权领图返回不可领结果。"""
    return plate_licensing.pickup(
        order_id=payload.order_id,
        acceptance_no=payload.acceptance_no,
        editor=payload.editor,
        copies=payload.copies,
    )


@router.get("/deliveries")
def list_deliveries() -> dict[str, Any]:
    """数字化采集交付记录：实际用途、图版权限与领图份数。"""
    items = plate_licensing.list_deliveries()
    return {"items": items, "total": len(items)}


@router.get("/publications/{publication_id}/license-check")
def publication_license_check(publication_id: int) -> dict[str, Any]:
    """出版成果核对入口：逐项列出素材能否取得与用图范围相符的印行放行凭证。"""
    result = plate_licensing.publication_license_check(publication_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"出版物 {publication_id} 不存在")
    return result


@router.get("/history")
def order_history(
    publication_id: int | None = Query(default=None),
    catalog: str | None = Query(default=None),
    editor: str | None = Query(default=None),
) -> dict[str, Any]:
    """办单历史：换图重提后仍可回查前一次的办单依据与清单。"""
    items = plate_licensing.order_history(
        publication_id=publication_id, catalog=catalog, editor=editor)
    return {"items": items, "total": len(items)}
