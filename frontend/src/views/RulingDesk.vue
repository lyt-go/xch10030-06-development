<template>
  <section class="page" data-module="ruling-desk">
    <header class="page-head">
      <div>
        <h2>标准换版例外办理工作台</h2>
        <p class="page-desc">
          新旧验收标准交替时，由工程管理人员出具适用标准裁定单；在此核对适用日期、
          调阅原标准原结论、查询返工可办理范围并汇总同一藏品的复验请求。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn primary" to="/standard_ruling">前往出具裁定单</RouterLink>
        <RouterLink class="btn" to="/restore_accept">前往修复验收</RouterLink>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <div class="desk-grid">
      <!-- 1. 适用日期核对 -->
      <section class="dash-section">
        <h3>① 回到标准管理核对适用日期</h3>
        <form class="analysis-form" @submit.prevent="runApplicability">
          <label>
            标准编号
            <input v-model="applicabilityForm.code" data-testid="appl-code" placeholder="如 GB/T 30685-2026" required />
          </label>
          <label>
            业务日期
            <input v-model="applicabilityForm.businessDate" data-testid="appl-date" type="date" required />
          </label>
          <button class="btn primary" type="submit">核对</button>
        </form>
        <dl v-if="applicabilityResult" class="result-box">
          <dt>标准编号</dt><dd>{{ applicabilityResult['标准编号'] }}</dd>
          <dt>实施日期 / 当前状态</dt>
          <dd>{{ applicabilityResult['实施日期'] ?? '—' }} / {{ applicabilityResult['当前状态'] ?? '—' }}</dd>
          <dt>核对结论</dt>
          <dd :class="applicabilityResult['可适用'] ? 'text-ok' : 'text-danger'">
            {{ applicabilityResult['可适用'] ? '该日期可适用' : '该日期不可适用' }}
          </dd>
          <dt>说明</dt><dd>{{ applicabilityResult['原因'] }}</dd>
        </dl>
      </section>

      <!-- 2. 按旧单调历史标准 -->
      <section class="dash-section">
        <h3>② 按旧验收单调取原标准与原结论</h3>
        <form class="analysis-form" @submit.prevent="runHistorical">
          <label>
            验收记录ID
            <input v-model.number="historicalForm.acceptId" data-testid="hist-id" type="number" min="1" required />
          </label>
          <button class="btn primary" type="submit">调阅</button>
        </form>
        <dl v-if="historicalResult" class="result-box">
          <template v-if="historicalResult['found']">
            <dt>验收日期</dt><dd>{{ historicalResult['验收日期'] || '—' }}</dd>
            <dt>原标准编号</dt><dd>{{ historicalResult['原标准编号'] }}</dd>
            <dt>原标准名称</dt><dd>{{ historicalResult['原标准名称'] || '—' }}</dd>
            <dt>原标准状态</dt><dd>{{ historicalResult['原标准状态'] }}</dd>
            <dt>原验收结论</dt><dd>{{ historicalResult['原验收结论'] }}</dd>
            <dt>验收当日适用性</dt>
            <dd :class="historicalResult['验收当日适用性']?.['可适用'] ? 'text-ok' : 'text-danger'">
              {{ historicalResult['验收当日适用性']?.['原因'] }}
            </dd>
          </template>
          <template v-else>
            <dt class="text-danger">未找到</dt><dd>{{ historicalResult['原因'] }}</dd>
          </template>
        </dl>
      </section>

      <!-- 3. 返工可办理范围 -->
      <section class="dash-section">
        <h3>③ 查询本次返工仍可办理的范围</h3>
        <form class="analysis-form" @submit.prevent="runReworkScope">
          <label>
            原标准编号
            <input v-model="scopeForm.code" data-testid="scope-code" placeholder="如 GB/T 30685-2014" required />
          </label>
          <label>
            业务日期
            <input v-model="scopeForm.businessDate" data-testid="scope-date" type="date" required />
          </label>
          <button class="btn primary" type="submit">查询</button>
        </form>
        <div v-if="scopeResult" class="result-box">
          <p>
            仍可办理：
            <strong :class="scopeResult['仍可办理'] ? 'text-ok' : 'text-danger'">
              {{ scopeResult['仍可办理'] ? '是' : '否' }}
            </strong>
            ｜待核定返工材料 {{ (scopeResult['待核定返工材料'] as unknown[]).length }} 项
          </p>
          <h4>可沿用原标准办理的返工工序</h4>
          <ul class="mini-list">
            <li v-for="item in (scopeResult['可沿用原标准办理的返工工序'] as ScopeItem[])" :key="item['裁定单']">
              {{ item['裁定单'] }} · {{ item['工序名称'] }}（{{ item['适用类型'] }}，返工 {{ item['返工发生日期'] || '—' }}）
            </li>
            <li v-if="!(scopeResult['可沿用原标准办理的返工工序'] as unknown[]).length" class="muted">无</li>
          </ul>
          <h4>须按新标准办理的换版新增工序</h4>
          <ul class="mini-list">
            <li v-for="item in (scopeResult['须按新标准办理的新增工序'] as ScopeItem[])" :key="item['裁定单']">
              {{ item['裁定单'] }} · {{ item['工序名称'] }} → {{ item['适用标准编号'] }}
            </li>
            <li v-if="!(scopeResult['须按新标准办理的新增工序'] as unknown[]).length" class="muted">无</li>
          </ul>
        </div>
      </section>

      <!-- 4. 同藏品复验请求 -->
      <section class="dash-section">
        <h3>④ 同一藏品复验请求（原已验 / 跨期返工 / 换版新增）</h3>
        <form class="analysis-form" @submit.prevent="runReinspection">
          <label>
            藏品名称或编号
            <input v-model="reinspectionForm.artifact" data-testid="rein-artifact" placeholder="如 青铜鼎" required />
          </label>
          <button class="btn primary" type="submit">汇总</button>
        </form>
        <div v-if="reinspectionResult" class="result-box">
          <p>
            已签发裁定 {{ reinspectionResult['裁定单数量'] }} 份，
            覆盖验收工序 {{ reinspectionResult['验收工序数量'] }} 道，
            待核定材料 {{ reinspectionResult['待核定返工材料数'] }} 项，
            <strong :class="reinspectionResult['可提交复验'] ? 'text-ok' : 'text-danger'">
              {{ reinspectionResult['可提交复验'] ? '可提交复验' : '暂不可提交复验' }}
            </strong>
          </p>
          <div v-for="group in reinspectionGroups" :key="group.key" class="rein-group">
            <h4>{{ group.label }}（{{ group.items.length }}）</h4>
            <ul class="mini-list">
              <li v-for="item in group.items" :key="item['裁定单']">
                {{ item['裁定单'] }} · {{ item['工序名称'] }}
                <span class="muted">适用 {{ item['适用标准编号'] }} ｜原标准 {{ item['原标准编号'] || '—' }}</span>
                <span v-if="item['返工发生日期']" class="muted">｜返工 {{ item['返工发生日期'] }}</span>
              </li>
              <li v-if="!group.items.length" class="muted">无</li>
            </ul>
          </div>
        </div>
      </section>
    </div>

    <!-- 裁定单清单 -->
    <section class="dash-section" style="margin-top: 20px;">
      <h3>适用标准裁定单台账</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>编号</th><th>藏品</th><th>工序名称</th><th>适用类型</th>
              <th>适用标准</th><th>原标准</th><th>换版生效</th><th>返工发生</th>
              <th>待核定材料</th><th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rulings" :key="row.id" :data-status="String(row.status)">
              <td>RUL-{{ String(row.id).padStart(3, '0') }}</td>
              <td>{{ row['关联藏品'] }}</td>
              <td>{{ row['工序名称'] }}</td>
              <td><span class="tag">{{ row['适用类型'] }}</span></td>
              <td>{{ row['适用标准编号'] }}</td>
              <td>{{ row['原标准编号'] || '—' }}</td>
              <td>{{ row['换版生效日期'] || '—' }}</td>
              <td>{{ row['返工发生日期'] || '—' }}</td>
              <td>{{ row['待核定返工材料'] }}</td>
              <td>{{ row.status }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  checkStandardApplicability,
  fetchHistoricalStandard,
  fetchReinspectionRequest,
  fetchReworkScope,
  listEntries,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

type ScopeItem = {
  '裁定单': string
  '工序名称': string
  '适用类型': string
  '适用标准编号': string
  '返工发生日期'?: string
}

type ReinItem = ScopeItem & { '原标准编号': string }

interface ApplicabilityResult {
  '标准编号': string
  '业务日期': string
  '可适用': boolean
  '实施日期'?: string
  '当前状态'?: string
  '替代版本'?: string
  '适用范围'?: string
  '原因': string
}

interface HistoricalResult {
  found: boolean
  '验收记录ID'?: number
  '原因'?: string
  '验收日期'?: string
  '原标准编号'?: string
  '原标准名称'?: string
  '原标准状态'?: string
  '原验收结论'?: string
  '验收当日适用性'?: ApplicabilityResult
}

interface ScopeResult {
  '标准编号': string
  '仍可办理': boolean
  '可沿用原标准办理的返工工序': ScopeItem[]
  '须按新标准办理的新增工序': ScopeItem[]
  '待核定返工材料': ScopeItem[]
}

interface ReinResult {
  '藏品': string
  '裁定单数量': number
  '验收工序数量': number
  '原已验工序': ReinItem[]
  '跨期返工工序': ReinItem[]
  '换版后新增工序': ReinItem[]
  '待核定返工材料数': number
  '可提交复验': boolean
}

const errorMessage = ref('')
const rulings = ref<EntryRow[]>([])

const applicabilityForm = ref({ code: 'GB/T 30685-2026', businessDate: '2026-12-04' })
const applicabilityResult = ref<ApplicabilityResult | null>(null)

const historicalForm = ref({ acceptId: 1 })
const historicalResult = ref<HistoricalResult | null>(null)

const scopeForm = ref({ code: 'GB/T 30685-2014', businessDate: '2026-12-04' })
const scopeResult = ref<ScopeResult | null>(null)

const reinspectionForm = ref({ artifact: '青铜鼎' })
const reinspectionResult = ref<ReinResult | null>(null)

const reinspectionGroups = computed(() => {
  const r = reinspectionResult.value
  if (!r) return []
  return [
    { key: 'old', label: '原已验工序（原结论可追溯）', items: r['原已验工序'] ?? [] },
    { key: 'rework', label: '跨期返工工序（例外沿用原标准）', items: r['跨期返工工序'] ?? [] },
    { key: 'new', label: '换版后新增工序（按新标准、范围可复核）', items: r['换版后新增工序'] ?? [] },
  ]
})

async function guard<T>(fn: () => Promise<T>): Promise<T | null> {
  errorMessage.value = ''
  try {
    return await fn()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '查询失败'
    return null
  }
}

async function runApplicability() {
  applicabilityResult.value = await guard(() =>
    checkStandardApplicability(applicabilityForm.value.code, applicabilityForm.value.businessDate)
      .then((d) => d as unknown as ApplicabilityResult))
}

async function runHistorical() {
  historicalResult.value = await guard(() =>
    fetchHistoricalStandard(Number(historicalForm.value.acceptId))
      .then((d) => d as unknown as HistoricalResult))
}

async function runReworkScope() {
  scopeResult.value = await guard(() =>
    fetchReworkScope(scopeForm.value.code, scopeForm.value.businessDate)
      .then((d) => d as unknown as ScopeResult))
}

async function runReinspection() {
  reinspectionResult.value = await guard(() =>
    fetchReinspectionRequest(reinspectionForm.value.artifact)
      .then((d) => d as unknown as ReinResult))
}

onMounted(async () => {
  const page = await guard(() => listEntries('standard_ruling'))
  if (page) rulings.value = page.items
  await Promise.all([runApplicability(), runHistorical(), runReworkScope(), runReinspection()])
})
</script>

<style scoped>
.desk-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
@media (max-width: 960px) {
  .desk-grid { grid-template-columns: 1fr; }
}
.dash-section {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
}
.dash-section h3 { margin: 0 0 10px; font-size: 15px; }
.dash-section h4 { margin: 10px 0 4px; font-size: 13px; }
.result-box {
  background: #f8fafc;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
}
.result-box dl {
  display: grid;
  grid-template-columns: 130px 1fr;
  gap: 4px 10px;
  margin: 0;
}
.result-box dt { color: var(--muted); font-size: 12px; }
.result-box dd { margin: 0; }
.mini-list { margin: 0; padding-left: 18px; font-size: 13px; }
.mini-list li { margin-bottom: 3px; }
.rein-group { margin-bottom: 8px; }
.text-ok { color: #16a34a; }
.text-danger { color: #dc2626; }
.muted { color: var(--muted); }
.tag {
  display: inline-block;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 10px;
  background: #dbeafe;
  color: #2563eb;
}
</style>
