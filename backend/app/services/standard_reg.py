"""标准管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

除通用资源能力外，提供标准适用日期核对与历史标准查询，
供新旧版本交替期的适用标准裁定和修复验收复用。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class StandardRegService(BaseModuleService):
    MODULE = "standard_reg"
    ENTITY = "标准文献"
    OPERATION_TERM = "登记标准"
    ACTION_HOLD = None
    LIST_FIELDS = ["标准编号", "标准名称", "发布机构", "适用范围", "实施日期", "替代版本", "管理员", "备注说明"]
    REQUIRED_FIELDS = ["标准编号", "标准名称", "发布机构"]
    STATUS_ORDER = ["现行", "即将实施", "已废止", "更新中"]
    ACTION_RULES = {"登记标准": "现行", "确认现行": "即将实施", "标记废止": "已废止", "更新版本": "更新中"}
    NEGATIVE_ACTIONS = []

    # ── 适用日期核对：某一业务日期下该标准是否处于适用窗口 ────────────

    def check_applicability(self, code: str, business_date: str) -> dict[str, Any]:
        standard = next(
            (row for row in store.rows(self.MODULE) if row.get("标准编号") == code),
            None,
        )
        if standard is None:
            return {
                "标准编号": code, "业务日期": business_date, "可适用": False,
                "原因": "标准未登记", "标准": None,
            }
        effective_date = str(standard.get("实施日期") or "")
        reasons: list[str] = []
        applicable = True

        if effective_date and business_date < effective_date:
            applicable = False
            reasons.append(f"业务日期 {business_date} 早于实施日期 {effective_date}，标准尚未生效")
        if standard.get("status") == "已废止":
            # 已废止标准在其实施日期之后、废止换版之前的历史窗口内仍可被历史结论调阅
            reasons.append(
                f"标准已废止（替代版本：{standard.get('替代版本') or '—'}），"
                "仅可作为验收当时的历史标准调阅，不得用于新增验收"
            )
        if standard.get("status") == "即将实施":
            applicable = False
            reasons.append("标准尚未实施，当前业务日期不可适用")

        return {
            "标准编号": code,
            "业务日期": business_date,
            "可适用": applicable,
            "实施日期": effective_date,
            "当前状态": standard.get("status"),
            "替代版本": standard.get("替代版本"),
            "适用范围": standard.get("适用范围"),
            "原因": "；".join(reasons) or "标准在该业务日期处于适用窗口",
            "标准": standard,
        }

    # ── 按旧单查询确已采用的历史标准 ─────────────────────────────────

    def historical_standard_for_accept(self, accept_id: int) -> dict[str, Any]:
        accept = next(
            (row for row in store.rows("restore_accept") if int(row.get("id", -1)) == accept_id),
            None,
        )
        if accept is None:
            return {"验收记录ID": accept_id, "found": False, "原因": "验收记录不存在"}
        code = str(accept.get("验收标准") or "").strip()
        standard = next(
            (row for row in store.rows(self.MODULE) if row.get("标准编号") == code),
            None,
        )
        accept_date = str(accept.get("验收日期") or "")
        applicability = self.check_applicability(code, accept_date) if standard else None
        return {
            "found": True,
            "验收记录ID": accept_id,
            "验收日期": accept_date,
            "原标准编号": code,
            "原验收结论": accept.get("验收结果"),
            "原标准名称": standard.get("标准名称") if standard else None,
            "原标准状态": standard.get("status") if standard else "标准未登记",
            "验收当日适用性": applicability,
            "标准快照": standard,
        }
