"""适用标准裁定领域服务：新旧验收标准交替期的例外办理入口。

工程管理人员就某一藏品/方案下的验收工序出具《适用标准裁定单》，裁定：
- 原已验工序：调阅验收当时的原标准及原结论（切换前已确认的结论可追溯）；
- 跨期返工：新版标准生效通知后仍需返工的早交验工序，按例外规则沿用原标准，
  返工发生时间与换版生效日期都留在裁定上；
- 换版新增：版本交替之后才提交的待验工序，须给出可复核的适用范围。

同一道工序在有效裁定（待签发/已签发）未作废前，只能有一份办理依据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 例外适用规则：四类适用情形及其允许沿用的标准口径
RULING_TYPES = ("原已验", "跨期返工", "换版新增", "复验汇总")
# 只有这三类情形需要冻结验收当时的原标准与原结论
SNAPSHOT_TYPES = ("原已验", "跨期返工", "复验汇总")
# 返工/原已验情形必须有原标准；换版新增直接引用新版标准
REQUIRE_ORIGINAL_TYPES = ("原已验", "跨期返工", "复验汇总")


class StandardRulingService(BaseModuleService):
    MODULE = "standard_ruling"
    ENTITY = "适用标准裁定单"
    OPERATION_TERM = "出具裁定"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "关联藏品", "关联方案", "工序名称", "适用类型", "适用标准编号",
        "原标准编号", "适用范围说明", "换版生效日期", "返工发生日期",
        "原验收结论", "待核定返工材料", "裁定人", "裁定日期", "备注说明",
    ]
    REQUIRED_FIELDS = [
        "关联方案", "工序名称", "适用类型", "适用标准编号", "适用范围说明", "裁定人",
    ]
    STATUS_ORDER = ["待签发", "已签发", "已作废"]
    ACTION_RULES = {"签发裁定": "已签发", "作废裁定": "已作废"}
    NEGATIVE_ACTIONS = []

    # ── 登记：创建待签发裁定，并在创建时冻结历史快照 ──────────────────

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        ruling_type = str(values.get("适用类型") or "").strip()
        if ruling_type not in RULING_TYPES:
            return None, [f"适用类型须为：{'、'.join(RULING_TYPES)}"]

        process_key = str(values.get("工序名称") or "").strip()
        rows = store.rows(self.MODULE)

        # 同一道工序、同一份办理依据未作废前，不得再出具第二份有效裁定
        duplicate = next(
            (row for row in rows
             if row.get("工序名称") == process_key
             and row.get("关联方案") == str(values.get("关联方案") or "").strip()
             and row.get("status") in ("待签发", "已签发")),
            None,
        )
        if duplicate is not None:
            return None, [
                f"工序「{process_key}」已存在{duplicate['status']}的裁定单"
                f"（编号{duplicate['id']}），未作废前只能有一份有效办理依据"
            ]

        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1
        }
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["操作轨迹"] = []

        # 引用的标准必须在标准管理中登记
        standard = self._find_standard(str(values.get("适用标准编号") or ""))
        if standard is None:
            return None, [f"适用标准「{values.get('适用标准编号')}」未在标准管理登记，无法裁定"]

        if ruling_type in REQUIRE_ORIGINAL_TYPES and not str(
            values.get("原标准编号") or ""
        ).strip():
            return None, ["该适用类型须填写原标准编号，以便追溯验收当时的原标准"]

        # 关联到历史验收记录时，冻结验收当时的原标准、原结论与验收日期
        accept_id_raw = values.get("关联验收记录ID")
        accept = self._find_accept(accept_id_raw) if accept_id_raw not in (None, "") else None
        if accept_id_raw not in (None, "") and accept is None:
            return None, [f"关联验收记录 {accept_id_raw} 不存在，无法调取原标准与原结论"]
        if accept is not None:
            entry["关联验收记录ID"] = accept["id"]
            entry["原标准编号"] = accept.get("验收标准", "")
            entry["原验收结论"] = accept.get("验收结果", "")
            entry["原验收日期"] = accept.get("验收日期", "")
        else:
            entry["关联验收记录ID"] = None
            entry["原验收日期"] = values.get("原验收日期", "")

        entry["操作轨迹"].append(
            f"创建待签发裁定：适用类型 {ruling_type}，办理依据 {entry['适用标准编号']}"
        )
        rows.append(entry)
        return entry, []

    # ── 动作：签发前做例外规则校验，作废须留痕 ────────────────────────

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "签发裁定":
            if entry["status"] != "待签发":
                return None, f"裁定单当前为「{entry['status']}」，只有待签发裁定可以签发"
            error = self._validate_issuance(entry)
            if error:
                return None, error
            entry["status"] = "已签发"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["操作轨迹"].append(
                f"签发生效：返工发生日期 {entry.get('返工发生日期') or '—'}，"
                f"换版生效日期 {entry.get('换版生效日期') or '—'}"
            )
            return entry, "适用标准裁定单已签发，可作为验收办理依据"

        # 作废裁定：允许从待签发/已签发作废，作废后同工序才可重新出具
        if entry["status"] == "已作废":
            return None, "裁定单已作废，不能重复作废"
        entry["status"] = "已作废"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["操作轨迹"].append("裁定作废，原办理依据失效，同工序可重新出具裁定")
        return entry, "适用标准裁定单已作废"

    def _validate_issuance(self, entry: dict[str, Any]) -> str:
        ruling_type = entry.get("适用类型", "")
        switch_date = str(entry.get("换版生效日期") or "").strip()
        rework_date = str(entry.get("返工发生日期") or "").strip()

        # 返工发生的时间要在裁定上可见，且不得早于新版标准生效通知
        if ruling_type == "跨期返工":
            if not rework_date:
                return "跨期返工裁定须填写返工发生日期，返工时间须在裁定上可见"
            if not switch_date:
                return "跨期返工裁定须填写换版生效日期"
            if rework_date < switch_date:
                return (
                    f"返工发生日期 {rework_date} 早于换版生效日期 {switch_date}，"
                    "不属于新版标准生效后的跨期返工"
                )
        # 换版后新增工序须有可复核的适用范围
        if ruling_type == "换版新增" and not str(entry.get("适用范围说明") or "").strip():
            return "换版后新增工序须填写可复核的适用范围说明"
        # 待核定返工材料必须显式标明；材料未核定前裁定不得签发为有效办理依据
        material = str(entry.get("待核定返工材料") or "").strip()
        if not material:
            return "须注明是否还有返工材料等着核定（有/无）"
        if material not in ("无", "没有", "无待核定"):
            return (
                f"仍有返工材料等着核定（{material}），核定完成前不得签发裁定，"
                "核定后可作废重出或确认无待核定材料再签发"
            )
        return ""

    # ── 查询辅助 ─────────────────────────────────────────────────────

    @staticmethod
    def _find_standard(code: str) -> dict[str, Any] | None:
        code = str(code or "").strip()
        return next(
            (row for row in store.rows("standard_reg") if row.get("标准编号") == code),
            None,
        )

    @staticmethod
    def _find_accept(accept_id: Any) -> dict[str, Any] | None:
        try:
            target = int(accept_id)
        except (TypeError, ValueError):
            return None
        return next(
            (row for row in store.rows("restore_accept") if int(row.get("id", -1)) == target),
            None,
        )

    def effective_ruling_for_process(self, process_key: str) -> dict[str, Any] | None:
        """返回某道工序当前唯一有效的已签发裁定。"""
        process_key = str(process_key or "").strip()
        return next(
            (row for row in store.rows(self.MODULE)
             if row.get("工序名称") == process_key and row.get("status") == "已签发"),
            None,
        )

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": "适用标准裁定状态记录",
            "count": len(rows),
            "by_status": {
                status: sum(1 for row in rows if row.get("status") == status)
                for status in self.STATUS_ORDER
            },
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
