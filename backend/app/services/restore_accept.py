"""修复验收领域服务：验收通过前必须读取适用标准裁定单。

规则：
- 通过验收：读取已签发的适用标准裁定单，确认本次对应哪几个工序、
  是否还有返工材料等着核定；无裁定或仍有待核定返工材料的不予通过。
- 提出整改/验收不通过：在验收记录上留痕，供后续返工时追溯原标准。
- 提交复验：依据已签发裁定生成一条待验收复验记录，同一件藏品可含
  原已验、跨期返工和换版后新增工序。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class RestoreAcceptService(BaseModuleService):
    MODULE = "restore_accept"
    ENTITY = "验收记录"
    OPERATION_TERM = "组织验收"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "关联藏品", "关联方案", "验收项目", "验收类型", "验收标准", "验收结果",
        "整改意见", "关联裁定单", "返工完成日期", "验收人", "验收日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联方案", "验收项目", "验收标准"]
    STATUS_ORDER = ["待验收", "验收中", "通过", "需整改", "不通过"]
    ACTION_RULES = {
        "组织验收": "验收中",
        "通过验收": "通过",
        "提出整改": "需整改",
        "验收不通过": "不通过",
        "提交复验": "待验收",
    }
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry: dict[str, Any] = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry.setdefault("验收类型", values.get("验收类型") or "初次验收")
        entry.setdefault("关联裁定单", values.get("关联裁定单") or "")
        entry.setdefault("返工完成日期", values.get("返工完成日期") or "")
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["操作轨迹"] = [
            f"登记待验收记录：验收类型 {entry['验收类型']}，登记标准 {entry['验收标准']}"
        ]
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "通过验收":
            return self._pass_with_ruling(entry)
        if action == "提交复验":
            return self._submit_reinspection(entry)

        # 组织验收 / 提出整改 / 验收不通过：沿用基类状态流转并留痕
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS or action == "提出整改"
        trail = f"{action}：状态变更为{target}"
        if action == "提出整改":
            trail += f"，整改意见「{entry.get('整改意见') or '—'}」，原标准 {entry.get('验收标准')}"
        entry.setdefault("操作轨迹", []).append(trail)
        return entry, f"{self.ENTITY}已{action}"

    # ── 通过验收：读取适用标准裁定单 ─────────────────────────────────

    def _pass_with_ruling(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        ruling = self._lookup_ruling(entry)
        if ruling is None:
            return None, (
                "通过验收前须读取适用标准裁定单：未找到该工序已签发的有效裁定，"
                "请先由工程管理人员出具并签发裁定单"
            )
        pending_material = str(ruling.get("待核定返工材料") or "").strip()
        if pending_material and pending_material not in ("无", "没有", "无待核定"):
            return None, (
                f"裁定单 {ruling['id']} 标明仍有返工材料等着核定（{pending_material}），"
                "核定完成前不得通过验收"
            )

        entry["status"] = "通过"
        entry["pending"] = False
        entry["abnormal"] = False
        # 以裁定单冻结的适用标准作为本次验收依据
        entry["关联裁定单"] = f"RUL-{ruling['id']:03d}"
        entry["验收标准"] = ruling.get("适用标准编号", entry.get("验收标准"))
        entry.setdefault("操作轨迹", []).append(
            f"通过验收：读取裁定单 RUL-{ruling['id']:03d}（{ruling.get('适用类型')}），"
            f"适用标准 {ruling.get('适用标准编号')}，"
            f"覆盖工序「{ruling.get('工序名称')}」，待核定返工材料：{pending_material or '无'}"
        )
        return entry, (
            f"验收通过：依据裁定单 RUL-{ruling['id']:03d} 适用 {ruling.get('适用标准编号')}，"
            f"对应工序「{ruling.get('工序名称')}」，无待核定返工材料"
        )

    # ── 提交复验：按裁定单生成待验收复验记录 ─────────────────────────

    def _submit_reinspection(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") not in ("需整改", "不通过", "验收中"):
            return None, f"验收记录当前为「{entry.get('status')}」，只有需整改/不通过的工序可提交复验"
        ruling = self._lookup_ruling(entry)
        if ruling is None:
            return None, "提交复验须关联已签发的适用标准裁定单作为办理依据"

        rows = store.rows(self.MODULE)
        new_entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "关联藏品": entry.get("关联藏品", ""),
            "关联方案": entry.get("关联方案", ""),
            "验收项目": f"{entry.get('验收项目')}（复验）",
            "验收类型": "复验",
            "验收标准": ruling.get("适用标准编号", entry.get("验收标准")),
            "验收结果": "待复验",
            "整改意见": "",
            "关联裁定单": f"RUL-{ruling['id']:03d}",
            "返工完成日期": ruling.get("返工发生日期", ""),
            "验收人": entry.get("验收人", ""),
            "验收日期": "",
            "备注说明": f"依据裁定单 RUL-{ruling['id']:03d} 提交复验，适用类型：{ruling.get('适用类型')}",
            "status": "待验收",
            "pending": True,
            "abnormal": False,
            "操作轨迹": [
                f"原验收记录 {entry['id']} 提交复验；裁定单 RUL-{ruling['id']:03d}，"
                f"适用范围：{ruling.get('适用范围说明')}"
            ],
        }
        rows.append(new_entry)
        entry.setdefault("操作轨迹", []).append(
            f"提交复验：生成复验记录 {new_entry['id']}，依据裁定单 RUL-{ruling['id']:03d}"
        )
        return new_entry, (
            f"复验请求已提交，生成待验收复验记录 {new_entry['id']}，"
            f"依据裁定单 RUL-{ruling['id']:03d}"
        )

    # ── 裁定单读取：显式关联优先，否则按工序名称匹配唯一有效裁定 ──────

    @staticmethod
    def _lookup_ruling(entry: dict[str, Any]) -> dict[str, Any] | None:
        rulings = store.rows("standard_ruling")
        ref = str(entry.get("关联裁定单") or "").strip()
        if ref:
            ref_id = ref.upper().replace("RUL-", "").lstrip("0") or "0"
            matched = next(
                (row for row in rulings
                 if str(row.get("id")) == ref_id and row.get("status") == "已签发"),
                None,
            )
            if matched:
                return matched
        process_key = str(entry.get("验收项目") or "").strip()
        effective = [
            row for row in rulings
            if row.get("工序名称") == process_key and row.get("status") == "已签发"
        ]
        return effective[0] if len(effective) == 1 else None
