"""端到端验收：新旧标准交替期的例外办理全链路。

覆盖需求：
1. 缺少例外入口 → 出具适用标准裁定单（工程管理人员）
2. 同一藏品两道不同日期完工的验收工序，早交验者收到新版生效通知后返工
3. 切换前已确认工序可调取验收当时的原标准及原结论
4. 换版后才提交的待验工序有可复核适用范围；返工时间在裁定上可见
5. 尚未签发的同一道工序只能有一份有效办理依据
6. 修复验收通过时读取裁定单，确认对应工序与待核定返工材料
7. 含原已验/跨期返工/换版新增的同一藏品提交复验请求
8. 回标准管理核对适用日期、按旧单查历史标准、查返工可办理范围
"""
import json
import urllib.request
import urllib.error
import urllib.parse

import os

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8011")
PASS, FAIL = [], []


def qpath(path, **params):
    if not params:
        return path
    query = urllib.parse.urlencode(params)
    return f"{path}?{query}"


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))


print("== 1. 切换前已确认工序：原标准与原结论可追溯 ==")
st, payload = call("GET", "/api/cross/historical-standard/1")
check("按旧单查到历史标准", payload["found"] and payload["原标准编号"] == "GB/T 30685-2014")
check("原结论可追溯", payload["原验收结论"] == "修复效果良好")
check("原标准已废止但可历史调阅", payload["原标准状态"] == "已废止")
check("验收当日标准处于适用窗口", payload["验收当日适用性"]["可适用"] is True)

print("== 2. 回标准管理核对适用日期 ==")
st, payload = call("GET", qpath("/api/cross/standard-applicability", code="GB/T 30685-2026", business_date="2026-10-01"))
check("新版标准在生效日前不可适用", payload["可适用"] is False)
st, payload = call("GET", qpath("/api/cross/standard-applicability", code="GB/T 30685-2026", business_date="2026-12-01"))
check("新版标准在生效日后可适用", payload["可适用"] is True)
st, payload = call("GET", qpath("/api/cross/standard-applicability", code="GB/T 30685-2014", business_date="2026-12-01"))
check("旧版标准已废止不可用于新增验收", "历史标准调阅" in payload["原因"])

print("== 3. 同一道工序未签发前只能有一份有效办理依据 ==")
st, payload = call("POST", "/api/standard_ruling", {"values": {
    "关联藏品": "甲骨文残片", "关联方案": "甲骨文残片修复方案", "工序名称": "骨片加固状态",
    "适用类型": "复验汇总", "适用标准编号": "WW/T 0053-2014", "原标准编号": "WW/T 0053-2014",
    "适用范围说明": "重复出具应被拒绝", "换版生效日期": "2026-11-01", "返工发生日期": "2026-11-10",
    "待核定返工材料": "无", "裁定人": "工程管理部 周敏", "裁定日期": "2026-12-04",
}})
check("重复出具被拒（只能有一份有效依据）", st == 200 and payload["ok"] is False, payload.get("message"))

st, payload = call("POST", "/api/standard_ruling", {"values": {
    "关联藏品": "青铜鼎", "关联方案": "青铜鼎修复方案", "工序名称": "整体修复效果",
    "适用类型": "原已验", "适用标准编号": "GB/T 30685-2014", "原标准编号": "GB/T 30685-2014",
    "适用范围说明": "已签发裁定的工序同样不得重复", "待核定返工材料": "无",
    "裁定人": "工程管理部 周敏", "裁定日期": "2026-12-04",
}})
check("已签发工序重复出具被拒", payload["ok"] is False, payload.get("message"))

print("== 4. 跨期返工裁定：返工时间在裁定上可见且不早于换版日 ==")
st, payload = call("POST", "/api/standard_ruling", {"values": {
    "关联藏品": "青花瓷瓶", "关联方案": "青花瓷瓶修复方案", "工序名称": "裂纹粘接质量",
    "适用类型": "跨期返工", "适用标准编号": "WW/T 0063-2015", "原标准编号": "WW/T 0063-2015",
    "适用范围说明": "返工日期早于换版日应被拒绝", "换版生效日期": "2026-11-01",
    "返工发生日期": "2026-10-20", "待核定返工材料": "无",
    "裁定人": "工程管理部 周敏", "裁定日期": "2026-12-04",
}})
check("创建待签发裁定成功", payload["ok"] is True, payload.get("message"))
ruling_id = payload["entry"]["id"]
st, payload = call("POST", f"/api/standard_ruling/{ruling_id}/actions", {"action": "签发裁定"})
check("返工早于换版日签发被拒", payload["ok"] is False, payload.get("message"))

st, payload = call("GET", f"/api/standard_ruling/{ruling_id}")
payload["返工发生日期"] = "2026-11-15"
# 通过作废重出修正返工日期
st, void_res = call("POST", f"/api/standard_ruling/{ruling_id}/actions", {"action": "作废裁定"})
check("问题裁定可作废", void_res["ok"] is True)
st, payload = call("POST", "/api/standard_ruling", {"values": {
    "关联藏品": "青花瓷瓶", "关联方案": "青花瓷瓶修复方案", "工序名称": "裂纹粘接质量",
    "适用类型": "跨期返工", "适用标准编号": "WW/T 0063-2015", "原标准编号": "WW/T 0063-2015",
    "适用范围说明": "生效通知后返工，例外沿用原标准", "换版生效日期": "2026-11-01",
    "返工发生日期": "2026-11-15", "待核定返工材料": "无",
    "裁定人": "工程管理部 周敏", "裁定日期": "2026-12-04",
}})
new_id = payload["entry"]["id"]
st, payload = call("POST", f"/api/standard_ruling/{new_id}/actions", {"action": "签发裁定"})
check("返工晚于换版日可签发", payload["ok"] is True and payload["entry"]["返工发生日期"] == "2026-11-15",
      payload.get("message"))

print("== 5. 待核定返工材料未清，验收不得通过 ==")
# 甲骨文裁定单 4 仍待签发且有未核定材料：先签发也应提示材料问题
st, payload = call("POST", "/api/standard_ruling/4/actions", {"action": "签发裁定"})
check("有待核定材料时签发被拦截", payload["ok"] is False, payload.get("message"))

# 青铜鼎 id6 跨期返工，裁定 RUL-002 已签发且材料为无 → 可通过
st, before = call("GET", "/api/restore_accept/6")
st, payload = call("POST", "/api/restore_accept/6/actions", {"action": "通过验收"})
check("有已签发裁定且无待核定材料 → 验收通过",
      payload["ok"] and payload["entry"]["status"] == "通过", payload.get("message"))
check("通过时记录对应工序与裁定单", "RUL-002" in payload["entry"]["关联裁定单"])
check("操作轨迹含读取裁定单说明", any("读取裁定单" in t for t in payload["entry"]["操作轨迹"]))

# 无裁定的验收记录（id2 青花瓷瓶裂纹粘接，无已签发匹配工序名以外）——用 id4 验收中记录
st, payload = call("POST", "/api/restore_accept/4/actions", {"action": "通过验收"})
check("无有效裁定时通过验收被拒", payload["ok"] is False, payload.get("message"))

print("== 6. 待核定材料阻断：给甲骨文补一份材料未清的已签发言明 ==")
# 裁定4待签发且有材料；直接对 id5 做通过 → 无已签发裁定（4未签发）应被拒
st, payload = call("POST", "/api/restore_accept/5/actions", {"action": "通过验收"})
check("裁定未签发时验收通过被拒", payload["ok"] is False, payload.get("message"))

print("== 7. 提交复验：生成待验收复验记录并关联裁定 ==")
# id6 已通过；复验以需整改记录为入口。用甲骨文 id5（需整改）——其裁定未签发，应拒
st, payload = call("POST", "/api/restore_accept/5/actions", {"action": "提交复验"})
check("无已签发裁定时复验被拒", payload["ok"] is False, payload.get("message"))

# 把裁定4材料核清后签发，再复验
st, ruling4 = call("GET", "/api/standard_ruling/4")
ruling4["待核定返工材料"] = "无"
# 无更新接口：作废后重新出具
call("POST", "/api/standard_ruling/4/actions", {"action": "作废裁定"})
st, payload = call("POST", "/api/standard_ruling", {"values": {
    "关联藏品": "甲骨文残片", "关联方案": "甲骨文残片修复方案", "工序名称": "骨片加固状态",
    "适用类型": "复验汇总", "适用标准编号": "WW/T 0053-2014", "原标准编号": "WW/T 0053-2014",
    "适用范围说明": "返工材料已核定，沿用原规范复验", "换版生效日期": "2026-11-01",
    "返工发生日期": "2026-11-10", "待核定返工材料": "无",
    "裁定人": "工程管理部 周敏", "裁定日期": "2026-12-04",
    "关联验收记录ID": 5,
}})
r5 = payload["entry"]["id"]
st, payload = call("POST", f"/api/standard_ruling/{r5}/actions", {"action": "签发裁定"})
check("材料核清后裁定可签发", payload["ok"] is True, payload.get("message"))
st, payload = call("POST", "/api/restore_accept/5/actions", {"action": "提交复验"})
check("复验请求提交成功", payload["ok"] and payload["entry"]["验收类型"] == "复验",
      payload.get("message"))
check("复验记录为待验收且关联裁定单",
      payload["entry"]["status"] == "待验收" and f"RUL-{r5:03d}" in payload["entry"]["关联裁定单"])

print("== 8. 同一藏品复验请求：原已验/跨期返工/换版新增三类齐全 ==")
st, payload = call("GET", qpath("/api/cross/reinspection-request", artifact="青铜鼎"))
check("青铜鼎含原已验工序", len(payload["原已验工序"]) >= 1)
check("青铜鼎含跨期返工工序", len(payload["跨期返工工序"]) >= 1)
check("青铜鼎含换版后新增工序", len(payload["换版后新增工序"]) >= 1)
check("无待核定材料时可提交复验", payload["可提交复验"] is True)
types = {g["适用类型"] for g in (payload["原已验工序"] + payload["跨期返工工序"]
                                  + payload["换版后新增工序"])}
check("三类适用情形齐备", types == {"原已验", "跨期返工", "换版新增"}, str(types))

print("== 9. 返工仍可办理范围查询 ==")
st, payload = call("GET", qpath("/api/cross/rework-scope", code="GB/T 30685-2014", business_date="2026-12-04"))
check("可沿用原标准的返工工序已列出", len(payload["可沿用原标准办理的返工工序"]) >= 2)
check("换版新增工序归入新标准范围", len(payload["须按新标准办理的新增工序"]) >= 1)
check("仍可办理标记为真", payload["仍可办理"] is True)
names = {x["工序名称"] for x in payload["可沿用原标准办理的返工工序"]}
check("跨期返工工序在可办理清单", "表面封护层耐蚀检查" in names, str(names))

print("== 10. 换版后新增工序适用范围可复核 ==")
st, payload = call("GET", "/api/standard_ruling/3")
check("换版新增裁定含可复核适用范围", "第6.2条" in payload["适用范围说明"])
check("换版新增按新版标准", payload["适用标准编号"] == "GB/T 30685-2026")

print()
print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
if FAIL:
    print("失败项：", FAIL)
    raise SystemExit(1)
