export type AssignableRole = 'admin' | 'employee' | 'accountant' | 'project_manager' | 'gantt_viewer';
export type UserRole = AssignableRole | 'superadmin';
export type AppModule = 'procurement' | 'users' | 'measurements' | 'installation' | 'gantt' | 'pm';

/** Response body of GET /auth/me — see ADR-0024 §2/§4. */
export interface CurrentUser {
  modules?: AppModule[];
  payment_pm_id?: number | null;
  id: string;
  email: string;
  name: string | null;
  role: UserRole;
}

/** Row shape from GET/POST/PATCH /users — admin-only, ADR-0024 §2. */
export interface User {
  id: string;
  email: string;
  name: string | null;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface UserCreate {
  email: string;
  role: AssignableRole;
}

/** PATCH-семантика: только заданные поля отправляются на backend, см. diff(). */
export interface UserUpdate {
  role?: AssignableRole;
  is_active?: boolean;
}

export interface DeliveryPolicy {
  flat_fee: number;
  free_shipping_threshold: number | null;
  per_order_min_amount: number;
  lead_time_days: number;
}

export interface Supplier {
  id: string;
  name: string;
  short_name: string | null;
  contacts: string | null;
  currency: string;
  delivery_policy: DeliveryPolicy;
  website: string | null;
  region: string | null;
  catalog_link: string | null;
  status: string | null;
  payment_terms: string | null;
  portal_url: string | null;
  comments: string | null;
  /** Admin-only participation gate for the ILP allocation solver — not the
   * same as "has an active price" (see ADR-0041). */
  is_active_for_allocation: boolean;
}

export interface SupplierCreate {
  name: string;
  contacts?: string | null;
  currency?: string;
  delivery_policy?: DeliveryPolicy;
}

/** PATCH-семантика: только заданные поля отправляются на backend, см. diff(). */
export interface SupplierUpdate {
  name?: string;
  short_name?: string | null;
  contacts?: string | null;
  currency?: string;
  delivery_policy?: DeliveryPolicy;
  website?: string | null;
  region?: string | null;
  catalog_link?: string | null;
  status?: string | null;
  payment_terms?: string | null;
  portal_url?: string | null;
  comments?: string | null;
  is_active_for_allocation?: boolean;
}

export interface Office {
  id: string;
  supplier_id: string;
  address: string;
  region: string | null;
}

export interface OfficeCreate {
  address: string;
  region?: string | null;
}

export interface OfficeUpdate {
  address?: string;
  region?: string | null;
}

export interface SupplierContact {
  id: string;
  supplier_id: string;
  office_id: string | null;
  name: string;
  role: string | null;
  phone: string | null;
  email: string | null;
}

export interface SupplierContactCreate {
  name: string;
  role?: string | null;
  phone?: string | null;
  email?: string | null;
  office_id?: string | null;
}

export interface SupplierContactUpdate {
  name?: string;
  role?: string | null;
  phone?: string | null;
  email?: string | null;
  office_id?: string | null;
}

/** GET /suppliers/{id} — offices/supplier_contacts вложены, не отдельными запросами. */
export interface SupplierDetail extends Supplier {
  offices: Office[];
  supplier_contacts: SupplierContact[];
}

export interface Material {
  id: string;
  internal_sku: string;
  canonical_name: string;
  category_name: string;
  unit: string;
  attributes: Record<string, unknown>;
  /** Colors available for this material at the same price, extracted from
   * canonical_name at import time — null/empty means no color choice
   * applies. See ADR-0031 п.1. */
  color_options?: string[] | null;
  /** Exact substring in canonical_name to replace when resolving a color
   * choice — see resolve_material_name in ../lib/materialNaming. ADR-0031 п.4. */
  color_fragment?: string | null;
}

/** internal_sku is never sent — generated server-side from Category.sku_prefix,
 * see ADR-0034 п.4. */
export interface MaterialCreate {
  canonical_name: string;
  category_id: string;
  unit: string;
  attributes?: Record<string, unknown>;
}

/** Row shape from GET/POST/PATCH/DELETE /categories — admin-only, ADR-0034 п.5. */
export interface Category {
  id: string;
  name: string;
  /** Immutable after creation — see ADR-0034 п.5. */
  sku_prefix: string;
  requires_single_supplier: boolean;
  next_sku_number: number;
  /** Fixed display order (ADR-0042) — GET /categories is already sorted by
   * this field, so consumers don't need to re-sort the list itself; exposed
   * here so category-grouping UIs (groupByCategory) can build a name →
   * display_order lookup from useCategories(). Never sent on create/update. */
  display_order: number;
  created_at: string;
}

export interface CategoryCreate {
  name: string;
  sku_prefix: string;
  requires_single_supplier?: boolean;
}

/** sku_prefix is absent on purpose — immutable after creation, ADR-0034 п.5. */
export interface CategoryUpdate {
  name?: string;
  requires_single_supplier?: boolean;
}

export interface Price {
  id: string;
  material_id: string;
  supplier_id: string;
  price: number;
  currency: string;
  availability: number | null;
  min_order_qty: number | null;
  valid_from: string;
  valid_to: string | null;
  source_import_id: string | null;
}

export interface PriceCreate {
  material_id: string;
  supplier_id: string;
  price: number;
  currency?: string;
  availability?: number | null;
  min_order_qty?: number | null;
  valid_from: string;
  valid_to?: string | null;
}

export interface PriceUpdate {
  price?: number;
  currency?: string;
  availability?: number | null;
  min_order_qty?: number | null;
  valid_from: string;
  valid_to?: string | null;
}

export type ProjectStatus = 'draft' | 'calculated' | 'ordered' | 'completed';

export interface Project {
  id: string;
  title: string;
  created_by: string | null;
  status: ProjectStatus;
  created_at: string;
  /** Single color for the whole project's color-choice materials — null
   * means not chosen yet. Editable any time before order generation. See
   * ADR-0031 п.2. */
  color_choice?: string | null;
}

export interface ProjectCreate {
  title: string;
  created_by?: string | null;
  /** Optional template applied at creation only — see ADR-0032 §3. */
  template_id?: string | null;
}

/** One material entry of a ProjectTemplate — denormalized material fields
 * for display, no quantity (always applied as 1, see ADR-0032 §1). */
export interface ProjectTemplateItem {
  id: string;
  material_id: string;
  canonical_name: string;
  unit: string;
  category_name: string;
  /** Orders items inside their category group — see ADR-0049. */
  internal_sku: string;
}

export interface ProjectTemplate {
  id: string;
  name: string;
  created_at: string;
  items: ProjectTemplateItem[];
}

export interface ProjectTemplateCreate {
  name: string;
}

export interface ProjectItem {
  id: string;
  project_id: string;
  material_id: string;
  quantity: number;
}

export interface ProjectItemCreate {
  material_id: string;
  quantity: number;
}

/** One supplier's active Price for a material — "План" section, ADR-0016 §1/§4. */
export interface PlanCandidate {
  supplier_id: string;
  supplier_name: string;
  price: number;
  availability: number | null;
  /** Price.min_order_qty для этой пары -- см. ADR-0045. */
  min_order_qty?: number | null;
  /** max(required_quantity, min_order_qty) -- считается на backend,
   * CLAUDE.md принцип 4. См. ADR-0045. */
  order_qty?: number;
  /** order_qty * price -- реальная стоимость закупки, считается на
   * backend. См. ADR-0045. */
  order_total?: number;
  is_cheapest: boolean;
  /** availability задан и меньше order_qty (не required_quantity) --
   * считается на backend. См. ADR-0045. */
  availability_risk?: boolean;
}

/** One supplier's Order-derived response for a material — "Ответы поставщиков"
 * section, ADR-0016 §1/§3/§4. Only suppliers with an Order containing the
 * material appear. */
export interface SupplierResponse {
  supplier_id: string;
  supplier_name: string;
  quoted_price: number;
  received_price: number | null;
  confirmed_price: number | null;
  declined_at: string | null;
  decline_reason: string | null;
  is_cheapest: boolean;
}

export interface MaterialComparisonRow {
  project_item_id: string;
  material_id: string;
  /** ProjectItem.quantity -- см. ADR-0045. */
  required_quantity?: number;
  plan: PlanCandidate[];
  supplier_responses: SupplierResponse[];
}

export interface PriceComparisonOut {
  rows: MaterialComparisonRow[];
}

export interface LatestAllocationRun {
  id: string;
  created_at: string;
  status: AllocationRunStatus;
}

export interface ProjectWithItems extends Project {
  items: ProjectItem[];
  latest_allocation_run: LatestAllocationRun | null;
}

export interface AllocationLine {
  id: string;
  material_id: string;
  supplier_id: string;
  quantity: number;
  /** Исходная потребность материала, когда MOQ выбранного поставщика
   * создал излишек (quantity > needed_quantity). NULL/undefined = MOQ не
   * действовал. Optional (не только nullable) потому что AllocationLine
   * is constructed inline across many existing test fixtures without a
   * shared builder — see ADR-0045. */
  needed_quantity?: number | null;
  unit_price: number;
  line_total: number;
  overridden_at: string | null;
  original_supplier_id: string | null;
  original_unit_price: number | null;
  ordered_at: string | null;
}

export interface OrphanedMaterial {
  material_id: string;
  required_quantity: number;
  best_partial_supplier_id: string | null;
  best_partial_available: number | null;
  /** min_order_qty у best_partial_supplier_id, когда его availability
   * покрывает required_quantity, но материал всё равно orphaned из-за
   * MOQ -- см. ADR-0045. NULL/undefined = MOQ не является причиной. */
  best_partial_min_order_qty?: number | null;
}

export interface SupplierAllocationSummary {
  supplier_id: string;
  goods_total: number;
  delivery_fee: number;
  /** 7% (TAX_RATE) от goods_total, никогда от delivery_fee — см. ADR-0029 §5а. */
  tax_amount: number;
  /** goods_total + tax_amount + delivery_fee — см. ADR-0029 §5а. */
  total_with_tax: number;
  free_shipping_achieved: boolean;
  below_min_order: boolean;
}

export type AllocationRunStatus = 'ok' | 'infeasible';

export interface AllocationRun {
  id: string;
  project_id: string;
  created_at: string;
  algorithm_version: string | null;
  status: AllocationRunStatus;
  lines: AllocationLine[];
  orphaned_materials: OrphanedMaterial[];
  supplier_summaries: SupplierAllocationSummary[];
  /** Strict categories (Doors/Gutter/Profil/Mesh/Roof panels) actually split
   * across more than one supplier in the current line state — see ADR-0028 §4. */
  split_categories: string[];
}

export interface OrderItem {
  id: string;
  order_id: string;
  /** Null for a lightweight OrderItem with no catalog material — see
   * ADR-0033. raw_description carries the supplier's own line text instead. */
  material_id: string | null;
  /** Non-null exactly when material_id is null — see ADR-0033 §1. */
  raw_description: string | null;
  quantity: number;
  /** Перенесено из AllocationLine.needed_quantity при создании Order --
   * исходная потребность материала, когда MOQ создал излишек. NULL = MOQ
   * не действовал на момент расчёта. См. ADR-0045. */
  needed_quantity: number | null;
  quoted_price: number;
  received_price: number | null;
  /** Количество, которое поставщик прислал в ответе для этой уже сматченной
   * строки. NULL = ответа нет или ответ не содержал количества, не 0.
   * См. ADR-0039. */
  received_quantity: number | null;
  /** received_quantity - quantity. NULL при received_quantity === null, не
   * 0 — та же семантика "нет основания для сравнения", что price_delta.
   * См. ADR-0039. */
  quantity_delta: number | null;
  /** Наша целевая цена для торга — не факт от поставщика. См. ADR-0027. */
  target_price: number | null;
  confirmed_price: number | null;
  confirmed_at: string | null;
  declined_at: string | null;
  decline_reason: string | null;
  price_delta: number | null;
  price_delta_pct: number | null;
  /** quoted vs received (не quoted vs confirmed, как price_delta) — см.
   * ADR-0027 §3. NULL при received_price === null, не 0. */
  received_price_delta: number | null;
  received_price_delta_pct: number | null;
  /** Derived, not persisted — see ADR-0014 п.3. Set only when this declined
   * item caused the current override of its material's line in the
   * project's latest AllocationRun. */
  replaced_by_supplier_id: string | null;
  replaced_by_supplier_name: string | null;
  /** Non-null if replaced_by_supplier_id has an existing draft Order in
   * this project — see ADR-0014 п.3. */
  replacement_draft_order_id: string | null;
  /** Set only on the response to a PATCH that wrote confirmed_price and it
   * diverged from (or had no) active Price for (material_id, supplier_id) —
   * never populated on a plain GET. See ADR-0030 п.2/п.4.2. */
  price_divergence: PriceDivergence | null;
}

/** Mirrors backend PriceDivergenceOut — see ADR-0030 п.2. */
export interface PriceDivergence {
  action: 'update' | 'create';
  material_id: string;
  supplier_id: string;
  /** Active Price.price at comparison time. null when action="create" (no
   * active Price for this pair to compare against). */
  current_price: number | null;
  confirmed_price: number;
}

/** One row selection on the batch confirmation screen — see ADR-0030 п.4. */
export interface PriceUpdateSelection {
  order_item_id: string;
  apply: boolean;
}

/** Body for POST /orders/{order_id}/confirm-price-updates — see ADR-0030 п.4.3. */
export interface ConfirmPriceUpdatesIn {
  selections: PriceUpdateSelection[];
}

/** Result of processing one row — both applied and skipped/errored, so the
 * frontend can render the full outcome without a follow-up GET Order. */
export interface PriceUpdateResult {
  order_item_id: string;
  applied: boolean;
  price_id: string | null;
  action: 'update' | 'create' | null;
  /** Set if the row was stale (confirmed_price/active Price changed since
   * detection) or order_item_id wasn't recognized — applied stays false. */
  error: string | null;
}

export interface ConfirmPriceUpdatesOut {
  results: PriceUpdateResult[];
}

/** One supplier candidate from POST .../find-replacement — see ADR-0014 п.1. */
export interface ReplacementCandidate {
  supplier_id: string;
  supplier_name: string;
  price: number;
  availability: number | null;
  availability_risk: boolean;
}

/** Response body for POST .../find-replacement — see ADR-0014 п.5. line_id
 * is the AllocationLine to PATCH (ADR-0006) when a candidate is picked. */
export interface FindReplacementResult {
  line_id: string;
  candidates: ReplacementCandidate[];
}

export interface Order {
  id: string;
  project_id: string;
  supplier_id: string;
  status: string;
  created_at: string;
  total_amount: number;
  delivery_fee: number;
  /** 7% (TAX_RATE) от total_amount, снимок на момент создания Order —
   * nullable, NULL для Order, созданных до ADR-0029. См. ADR-0029 §5б. */
  tax_amount: number | null;
  /** total_amount + tax_amount + delivery_fee ("Отправлено"), computed
   * server-side; tax counted as 0 when tax_amount is null. */
  sent_total: number;
  /** Derived, non-persistent — computed on GET, see ADR-0026 §1. */
  expected_goods_total: number;
  /** Пересчитывается от expected_goods_total (после исключения отклонённых
   * позиций), не читается как снимок tax_amount — см. ADR-0029 §5в. */
  expected_tax_amount: number;
  expected_delivery_fee: number;
  expected_total: number;
  declined_amount: number;
  /** Derived, non-persistent — see ADR-0026 §2. */
  fully_declined: boolean;
  items: OrderItem[];
}

/** One prior draft Order for a supplier already conflicting with the current
 * run — see ADR-0012. A supplier can have more than one (the bug ADR-0012
 * fixes produced exactly this), so this is always read as a list, never a
 * single value. */
export interface ExistingDraftOrder {
  order_id: string;
  total_amount: number;
  has_confirmed_prices: boolean;
}

export interface SupplierWithExistingDrafts {
  supplier_id: string;
  supplier_name: string;
  existing_draft_orders: ExistingDraftOrder[];
}

/** Body of the 409 POST .../orders returns when replace_drafts is not true
 * and a supplier in the run already has a draft Order in this project — see
 * ADR-0012 п.4. */
export interface OrderDraftConflict {
  detail: 'draft_orders_exist';
  suppliers_with_existing_drafts: SupplierWithExistingDrafts[];
}

/** Per-supplier answer to a draft conflict — see ADR-0048: replace its
 * drafts, create an additional Order next to them, or create nothing. */
export type SupplierDraftAction = 'replace' | 'add' | 'skip';

export interface PurchaseRecord {
  id: string;
  project_id: string;
  supplier_id: string;
  raw_description: string;
  quantity: number;
  unit_price: number;
  material_id: string | null;
  created_at: string;
}

export interface PurchaseRecordCreate {
  supplier_id: string;
  raw_description: string;
  quantity: number;
  unit_price: number;
  material_id?: string | null;
}

export type PurchaseRecordUpdate = PurchaseRecordCreate;

/** One row of POST .../parse-response's "matched" category — see ADR-0018 §3a. */
export interface ParsedMatchedLine {
  order_item_id: string;
  raw_description: string;
  price: number;
  quantity: number | null;
  confidence: string;
  reasoning: string;
  /** True only when the backend post-match linked this line via a stored
   * order-response alias, not the model — see ADR-0046 §1. Such rows start
   * unchecked in "Применить все совпадения". */
  matched_by_alias: boolean;
  /** How a per-foot price became this per-piece price — ADR-0050. */
  price_note?: string | null;
  /** Line arithmetic didn't add up / couldn't convert — ADR-0050. */
  price_warning?: string | null;
}

/** One row of POST .../parse-response's "missing" category — see ADR-0018 §3b. */
export interface ParsedMissingItem {
  order_item_id: string;
  material_id: string | null;
  canonical_name: string;
  quantity: number;
  quoted_price: number;
}

/** One row of POST .../parse-response's "extra" category — see ADR-0018 §3c. */
export interface ParsedExtraLine {
  raw_description: string;
  price: number;
  quantity: number | null;
  confidence: string;
  reasoning: string;
  /** See ParsedMatchedLine.price_note / price_warning — ADR-0050. */
  price_note?: string | null;
  price_warning?: string | null;
}

/** Response body of POST /orders/{order_id}/parse-response — a preview,
 * nothing here is persisted server-side. See ADR-0018 §3. */
export interface ParseOrderResponseResult {
  matched: ParsedMatchedLine[];
  missing: ParsedMissingItem[];
  extra: ParsedExtraLine[];
}

/** Body of POST /orders/{order_id}/response-aliases — the "Связать" button,
 * see ADR-0046 §2. supplier_raw_name is the extra line's raw_description
 * verbatim. force=true overwrites a conflicting existing alias (after 409). */
export interface CreateResponseAliasIn {
  supplier_raw_name: string;
  supplier_sku: string | null;
  material_id: string;
  force: boolean;
}

export interface ResponseAlias {
  id: string;
  supplier_id: string;
  material_id: string;
  supplier_raw_name: string;
  supplier_sku: string | null;
  origin: string;
}

/** ApiError.detail of the 409 from POST .../response-aliases — the alias
 * already stored for this supplier text with a different material_id. */
export interface ResponseAliasConflict {
  message: string;
  existing: {
    material_id: string;
    canonical_name: string;
    created_at: string | null;
  };
}

/** planned_total/delta/delta_pct are null (not 0) when there is no Order yet
 * to compare against — see ADR-0008 п.4. */
export interface TotalComparison {
  purchased_total: number;
  planned_total: number | null;
  delta: number | null;
  delta_pct: number | null;
}

export interface SupplierTotal extends TotalComparison {
  supplier_id: string;
}

export interface PurchaseRecordListOut {
  records: PurchaseRecord[];
  project_total: TotalComparison;
  supplier_totals: SupplierTotal[];
}

/** One row of a price-list import — see ADR-0019 §4-5, ADR-0020.
 * `action` is null until the review screen applies or skips the row; until
 * then, the AI's *proposed* action is implicit: matched_material_id != null
 * means "match" was proposed, null means "new" was proposed. */
export interface PriceListEntry {
  id: string;
  supplier_raw_name: string;
  supplier_sku: string | null;
  matched_material_id: string | null;
  confidence: number | null;
  reasoning: string | null;
  price: number;
  currency: string;
  availability: number | null;
  min_order_qty: number | null;
  action: 'match' | 'new' | 'skip' | null;
  possible_duplicate_of: string[];
  current_active_price: number | null;
  /** Активный Price.min_order_qty для (поставщика, matched_material_id)
   * -- симметрично current_active_price. См. ADR-0045. */
  current_active_min_order_qty?: number | null;
}

export type PriceListImportStatus = 'pending_review' | 'approved' | 'rejected';

export interface PriceListImport {
  import_id: string;
  status: PriceListImportStatus;
  entries: PriceListEntry[];
}

export type ApplyPriceListEntryIn =
  | { action: 'match'; material_id: string }
  | { action: 'new'; category_id: string; canonical_name: string }
  | { action: 'skip' };

// --- Матрица цен «материалы × поставщики» (ADR-0054) -----------------------

export type PriceChange = 'up' | 'down' | 'same' | 'new';

export interface PriceChangeCounts {
  up: number;
  down: number;
  new: number;
  same: number;
}

export interface PriceMatrixCell {
  supplier_id: string;
  price_id: string;
  price: number;
  currency: string;
  valid_from: string;
  baseline_price: number | null;
  baseline_valid_from: string | null;
  change: PriceChange;
  change_pct: number | null;
  is_cheapest: boolean;
}

export interface PriceMatrixRow {
  material_id: string;
  internal_sku: string;
  canonical_name: string;
  unit: string;
  category_name: string | null;
  cells: PriceMatrixCell[];
}

export interface PriceMatrixSupplier {
  id: string;
  name: string;
  short_name: string | null;
  is_active_for_allocation: boolean;
  last_price_date: string | null;
  days_since_update: number | null;
  is_stale: boolean;
  active_price_count: number;
  changes: PriceChangeCounts;
}

export interface PriceMatrix {
  as_of: string;
  compare_to: string | null;
  /** Конец периода (ADR-0056): в ячейках цены на эту дату, а не текущие. */
  period_end: string | null;
  stale_after_days: number;
  suppliers: PriceMatrixSupplier[];
  rows: PriceMatrixRow[];
  summary: PriceChangeCounts;
}

export interface PriceHistoryEntry {
  id: string;
  price: number;
  currency: string;
  valid_from: string;
  valid_to: string | null;
  source: 'import' | 'order' | 'manual';
  import_id: string | null;
  import_uploaded_at: string | null;
  order_id: string | null;
  order_title: string | null;
  created_by_name: string | null;
  change: PriceChange | null;
  /** % к предыдущей версии, округлён до 0.1; null у первой версии. */
  change_pct: number | null;
}

/** Динамика цен по месяцам (ADR-0057). */
export interface PriceDynamicsMonth {
  /** YYYY-MM */
  month: string;
  start: string;
  /** Последний день месяца или сегодня для текущего. */
  end: string;
  is_partial: boolean;
}

export interface PriceDynamicsPoint {
  month: string;
  /** Среднее изменение по всем сравнимым позициям, % (0.01); null — нечего сравнить. */
  avg_change_pct: number | null;
  compared: number;
  up: number;
  down: number;
}

export interface PriceDynamicsSeries {
  supplier_id: string;
  name: string;
  short_name: string | null;
  points: PriceDynamicsPoint[];
}

export interface PriceDynamics {
  as_of: string;
  months: PriceDynamicsMonth[];
  overall: PriceDynamicsPoint[];
  suppliers: PriceDynamicsSeries[];
}
