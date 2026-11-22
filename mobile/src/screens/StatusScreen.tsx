import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { Feather } from '@expo/vector-icons';
import { apiFetch, type StoredSession } from '../lib/api';
import {
  SEGMENT_LABELS,
  formatCompactPkr,
  formatPct,
  formatPkr,
  toNum,
} from '../lib/format';
import { hapticTick } from '../lib/haptics';
import type {
  AppTab,
  LatestRiskAssessmentOut,
  TaxForecastResponse,
  TaxProfileOut,
  TaxSummaryResponse,
  TaxYear,
  TransactionOut,
  WealthSummaryResponse,
} from '../lib/types';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  SectionHeader,
} from '../components/UIPrimitives';

interface StatusScreenProps {
  session: StoredSession;
  taxYear: TaxYear;
  refreshTrigger: number;
  onSessionUpdate: (s: StoredSession | null) => void;
  onProfileLoaded: (p: TaxProfileOut | null) => void;
  onNavigateTab: (tab: AppTab) => void;
}

export function StatusScreen({
  session,
  taxYear,
  refreshTrigger,
  onSessionUpdate,
  onProfileLoaded,
  onNavigateTab,
}: StatusScreenProps) {
  const [summary, setSummary] = useState<TaxSummaryResponse | null>(null);
  const [profile, setProfile] = useState<TaxProfileOut | null>(null);
  const [wealth, setWealth] = useState<WealthSummaryResponse | null>(null);
  const [risk, setRisk] = useState<LatestRiskAssessmentOut | null>(null);
  const [forecast, setForecast] = useState<TaxForecastResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showTrace, setShowTrace] = useState(false);

  const loadData = useCallback(
    async (isPullRefresh = false, signal?: AbortSignal) => {
      if (isPullRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const [sumRes, profRes, txRes, wealthRes, riskRes] = await Promise.all([
          apiFetch<TaxSummaryResponse>(`/tax/summary?tax_year=${taxYear}`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<TaxProfileOut>(`/profile/${taxYear}`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<TransactionOut[]>(`/transactions?tax_year=${taxYear}&limit=300`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<WealthSummaryResponse>(`/wealth/summary?tax_year=${taxYear}`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<LatestRiskAssessmentOut | null>(
            `/analytics/risk-score/latest?tax_year=${taxYear}`,
            { session, onSessionUpdate, signal },
          ),
        ]);

        setSummary(sumRes);
        setProfile(profRes);
        onProfileLoaded(profRes);
        setWealth(wealthRes);
        setRisk(riskRes);

        const monthTotals = [0, 0, 0, 0, 0];
        const fyStartYear = taxYear - 1;
        for (const tx of txRes) {
          if (tx.direction !== 'CREDIT') continue;
          const [yStr, mStr] = tx.tx_date.split('-');
          const y = Number(yStr);
          const m = Number(mStr);
          if (y === fyStartYear && m >= 7 && m <= 11) {
            monthTotals[m - 7] += toNum(tx.amount_pkr);
          }
        }
        const hasTxSeries = monthTotals.some((v) => v > 0);
        const totalDeclared =
          toNum(sumRes.tax_result.normal_total_income_pkr) +
          toNum(sumRes.tax_result.ftr_income_total_pkr);
        const series = hasTxSeries
          ? monthTotals.map((v) => Math.round(v))
          : totalDeclared > 0
            ? Array.from({ length: 5 }, () => Math.round(totalDeclared / 12))
            : [500000, 520000, 510000, 540000, 560000];

        const fc = await apiFetch<TaxForecastResponse>('/analytics/forecast', {
          method: 'POST',
          session,
          onSessionUpdate,
          signal,
          body: {
            tax_year: taxYear,
            segment: profRes.taxpayer_segment,
            ytd_monthly_inflows_pkr: series,
            is_atl_filer: sumRes.tax_input.is_atl_filer,
            is_pseb_registered: sumRes.tax_input.is_pseb_registered,
            is_resident: sumRes.tax_input.is_resident,
            annualized_expense_ratio: 0.12,
            tax_already_paid_or_withheld_pkr: 0,
          },
        });
        setForecast(fc);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load tax status.');
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [session, taxYear, onSessionUpdate, onProfileLoaded],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadData(false, controller.signal);
    return () => controller.abort();
  }, [loadData, refreshTrigger]);

  if (loading && !summary) {
    return (
      <View style={styles.centerState}>
        <ActivityIndicator size="large" color={Colors.emerald} />
        <Text style={styles.loadingText}>Loading TY{taxYear} statutory ledger...</Text>
      </View>
    );
  }

  const res = summary?.tax_result;
  const refundable = toNum(res?.refundable_tax_pkr);
  const payable = toNum(res?.admitted_tax_payable_pkr);
  const isRefund = refundable > 0 && payable === 0;

  const p10 = toNum(forecast?.projected_tax_p10_pkr);
  const p50 = toNum(forecast?.projected_tax_p50_pkr);
  const p90 = toNum(forecast?.projected_tax_p90_pkr);
  const span = Math.max(1, p90 - p10);
  const p50PosPct = Math.max(8, Math.min(92, ((p50 - p10) / span) * 100));

  const distanceToNext = toNum(res?.slab_headroom.distance_to_next_slab_pkr);
  const nextThreshold = toNum(res?.slab_headroom.next_slab_threshold_pkr);
  const headroomProgress =
    nextThreshold > 0
      ? Math.max(6, Math.min(100, ((nextThreshold - distanceToNext) / nextThreshold) * 100))
      : 100;

  const wRes = wealth?.wealth_result;
  const isWealthReconciled = wRes?.reconciliation_status === 'RECONCILED';

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadData(true)}
          tintColor={Colors.emerald}
          colors={[Colors.emerald]}
        />
      }
    >
      {error ? (
        <ErrorBanner message={error} onRetry={() => void loadData(false)} />
      ) : null}

      {res ? (
        <>
          <Card style={styles.heroCard}>
            <View style={styles.heroTop}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={Typography.eyebrow}>
                  TY{res.tax_year} · {res.finance_act}
                </Text>
                <Text style={styles.heroSegment}>
                  {profile ? SEGMENT_LABELS[profile.taxpayer_segment] : res.taxpayer_classification}
                </Text>
              </View>
              <Badge
                label={res.taxpayer_classification === 'SALARIED' ? 'Salaried Regime' : 'Non-Salaried'}
                tone="slate"
              />
            </View>

            <View style={styles.heroMetricBlock}>
              <Text style={styles.heroMetricLabel}>Total Tax Chargeable</Text>
              <Text style={Typography.metricHero}>{formatPkr(res.total_tax_chargeable_pkr)}</Text>
              <View style={styles.heroChips}>
                <Badge
                  label={`Eff. Rate ${formatPct(res.effective_tax_rate_percent, 2)}`}
                  tone="emerald"
                />
                <Badge label={`Rule ${res.rule_version}`} tone="neutral" />
              </View>
            </View>

            <View style={styles.balanceSplit}>
              <View style={styles.balanceCell}>
                <Text style={styles.cellLabel}>WHT &amp; Advance Paid</Text>
                <Text style={styles.cellValue}>{formatPkr(res.total_wht_and_advance_paid_pkr)}</Text>
              </View>
              <View style={styles.verticalDivider} />
              <View style={styles.balanceCell}>
                <Text style={styles.cellLabel}>
                  {isRefund ? 'Refundable Tax' : 'Admitted Tax Payable'}
                </Text>
                <Text
                  style={[
                    styles.cellValue,
                    { color: isRefund ? Colors.emerald : payable > 0 ? Colors.crimson : Colors.inkPrimary },
                  ]}
                >
                  {formatPkr(isRefund ? res.refundable_tax_pkr : res.admitted_tax_payable_pkr)}
                </Text>
              </View>
            </View>

            <View style={styles.incomeGrid}>
              <View style={styles.incomeTile}>
                <Text style={styles.incomeLabel}>Normal Income</Text>
                <Text style={styles.incomeVal}>{formatCompactPkr(res.normal_total_income_pkr)}</Text>
              </View>
              <View style={styles.incomeTile}>
                <Text style={styles.incomeLabel}>FTR (§154A/7B)</Text>
                <Text style={styles.incomeVal}>{formatCompactPkr(res.ftr_income_total_pkr)}</Text>
              </View>
              <View style={styles.incomeTile}>
                <Text style={styles.incomeLabel}>Tax Credits</Text>
                <Text style={[styles.incomeVal, { color: Colors.emerald }]}>
                  {formatCompactPkr(res.total_tax_credits_pkr)}
                </Text>
              </View>
            </View>
          </Card>

          <Card style={{ gap: Spacing.md }}>
            <SectionHeader
              eyebrow="Marginal Bracket"
              title={res.slab_headroom.current_slab_label}
              right={
                <Badge
                  label={`Marginal ${formatPct(res.slab_headroom.current_marginal_rate, 0)}`}
                  tone="emerald"
                />
              }
            />
            <View style={styles.headroomTrack}>
              <View style={[styles.headroomFill, { width: `${headroomProgress}%` }]} />
            </View>
            <View style={styles.headroomMetaRow}>
              <Text style={styles.headroomMetaText}>
                {res.slab_headroom.distance_to_next_slab_pkr !== null
                  ? `${formatPkr(res.slab_headroom.distance_to_next_slab_pkr)} below next bracket (${formatPct(res.slab_headroom.next_marginal_rate, 0)})`
                  : 'Top statutory bracket / FTR regime active'}
              </Text>
            </View>
            {forecast ? (
              <View style={styles.reserveBox}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.reserveLabel}>Monthly Reserve Target (Conformal P50)</Text>
                  <Text style={styles.reserveValue}>
                    {formatPkr(forecast.recommended_monthly_reserve_pkr)} / mo
                  </Text>
                </View>
                <Badge label={`${forecast.months_observed}m YTD`} tone="slate" />
              </View>
            ) : null}
          </Card>

          {forecast ? (
            <Card style={{ gap: Spacing.md }}>
              <SectionHeader
                eyebrow="Split-Conformal Projection"
                title="Year-End Tax Interval (P10 – P90)"
                right={<Badge label="Conformal Ridge v1" tone="neutral" />}
              />

              <View style={styles.whiskerTrack}>
                <View style={styles.whiskerBand} />
                <View style={[styles.whiskerMedianDot, { left: `${p50PosPct}%` }]} />
              </View>

              <View style={styles.forecastCols}>
                <View style={styles.forecastCol}>
                  <Text style={styles.forecastTag}>P10 Lower</Text>
                  <Text style={styles.forecastTax}>{formatCompactPkr(forecast.projected_tax_p10_pkr)}</Text>
                  <Text style={styles.forecastInc}>{formatCompactPkr(forecast.projected_income_p10_pkr)}</Text>
                </View>
                <View style={[styles.forecastCol, styles.forecastColCenter]}>
                  <Text style={[styles.forecastTag, { color: Colors.emerald }]}>P50 Median</Text>
                  <Text style={[styles.forecastTax, { color: Colors.emerald }]}>
                    {formatCompactPkr(forecast.projected_tax_p50_pkr)}
                  </Text>
                  <Text style={styles.forecastInc}>{formatCompactPkr(forecast.projected_income_p50_pkr)}</Text>
                </View>
                <View style={[styles.forecastCol, { alignItems: 'flex-end' }]}>
                  <Text style={styles.forecastTag}>P90 Upper</Text>
                  <Text style={styles.forecastTax}>{formatCompactPkr(forecast.projected_tax_p90_pkr)}</Text>
                  <Text style={styles.forecastInc}>{formatCompactPkr(forecast.projected_income_p90_pkr)}</Text>
                </View>
              </View>

              {forecast.slab_jump_warning ? (
                <View style={styles.warnBox}>
                  <Feather name="trending-up" size={15} color={Colors.amber} style={{ marginTop: 2 }} />
                  <Text style={styles.warnText}>{forecast.slab_jump_message}</Text>
                </View>
              ) : null}
            </Card>
          ) : null}

          <View style={styles.dualRow}>
            <Card style={styles.halfCard}>
              <Text style={Typography.eyebrow}>Sec 116 Wealth</Text>
              <Text
                style={[
                  styles.halfValue,
                  { color: isWealthReconciled ? Colors.emerald : Colors.crimson },
                ]}
              >
                {wRes ? formatPkr(wRes.unreconciled_amount_pkr) : '—'}
              </Text>
              <Badge
                label={isWealthReconciled ? 'Reconciled' : wRes?.reconciliation_status ?? 'Pending'}
                tone={isWealthReconciled ? 'emerald' : 'crimson'}
              />
            </Card>

            <Card style={styles.halfCard}>
              <Text style={Typography.eyebrow}>FBR Audit Risk</Text>
              <Text style={styles.halfValue}>
                {risk ? `${risk.overall_score.toFixed(1)} / 100` : 'No Run'}
              </Text>
              <Badge
                label={risk ? `${risk.risk_band} RISK` : 'Clean Baseline'}
                tone={
                  !risk || risk.risk_band === 'LOW'
                    ? 'emerald'
                    : risk.risk_band === 'MEDIUM'
                      ? 'amber'
                      : 'crimson'
                }
              />
            </Card>
          </View>

          <Card style={{ gap: Spacing.sm }}>
            <SectionHeader eyebrow="Field Actions" title="Mobile Companion Shortcuts" />
            <View style={styles.shortcutRow}>
              <Button
                label="Scan Receipt / WHT"
                icon="camera"
                compact
                onPress={() => onNavigateTab('scan')}
                style={{ flex: 1 }}
              />
              <Button
                label="Review Queue"
                icon="layers"
                variant="secondary"
                compact
                onPress={() => onNavigateTab('queue')}
                style={{ flex: 1 }}
              />
            </View>
          </Card>

          {res.warnings.length > 0 ? (
            <Card style={{ gap: Spacing.sm }}>
              <SectionHeader eyebrow="Statutory Advisories" title={`Active Notices (${res.warnings.length})`} />
              {res.warnings.map((w, idx) => (
                <View key={idx} style={styles.warnBox}>
                  <Feather name="info" size={14} color={Colors.amber} style={{ marginTop: 2 }} />
                  <Text style={styles.warnText}>{w}</Text>
                </View>
              ))}
            </Card>
          ) : null}

          <Card style={{ gap: Spacing.sm }}>
            <Pressable
              onPress={() => {
                void hapticTick();
                setShowTrace((v) => !v);
              }}
              style={styles.traceToggle}
            >
              <View>
                <Text style={Typography.eyebrow}>Zero-LLM Auditability</Text>
                <Text style={Typography.sectionTitle}>
                  Deterministic Trace ({res.trace.length} Steps)
                </Text>
              </View>
              <Feather
                name={showTrace ? 'chevron-up' : 'chevron-down'}
                size={18}
                color={Colors.inkSecondary}
              />
            </Pressable>
            {showTrace ? (
              <View style={{ gap: Spacing.sm, marginTop: 4 }}>
                {res.trace.map((step) => (
                  <View key={step.step_id} style={styles.traceItem}>
                    <View style={styles.traceHead}>
                      <Text style={styles.traceLabel}>{step.label}</Text>
                      <Text style={styles.traceAmt}>{formatPkr(step.amount_pkr)}</Text>
                    </View>
                    <Text style={styles.traceRef}>{step.statutory_ref}</Text>
                    <Text style={styles.traceFormula}>{step.formula}</Text>
                  </View>
                ))}
              </View>
            ) : null}
          </Card>
        </>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: {
    flex: 1,
    backgroundColor: Colors.canvas,
  },
  content: {
    padding: Spacing.base,
    gap: Spacing.md,
    paddingBottom: Spacing.xl,
  },
  centerState: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.canvas,
  },
  loadingText: {
    fontSize: 13,
    color: Colors.inkMuted,
  },
  heroCard: {
    gap: Spacing.md,
    borderColor: Colors.borderStrong,
  },
  heroTop: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  heroSegment: {
    fontSize: 15,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  heroMetricBlock: {
    gap: 6,
  },
  heroMetricLabel: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  heroChips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.xs,
    marginTop: 2,
  },
  balanceSplit: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    padding: Spacing.md,
    gap: Spacing.md,
  },
  balanceCell: {
    flex: 1,
    gap: 2,
  },
  verticalDivider: {
    width: 1,
    alignSelf: 'stretch',
    backgroundColor: Colors.borderStrong,
  },
  cellLabel: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  cellValue: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.inkPrimary,
    fontVariant: ['tabular-nums'],
  },
  incomeGrid: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  incomeTile: {
    flex: 1,
    backgroundColor: Colors.canvas,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    paddingHorizontal: Spacing.sm,
    paddingVertical: Spacing.sm,
    gap: 2,
  },
  incomeLabel: {
    fontSize: 10,
    fontWeight: '600',
    color: Colors.inkMuted,
    textTransform: 'uppercase',
  },
  incomeVal: {
    fontSize: 13,
    fontWeight: '700',
    color: Colors.inkPrimary,
    fontVariant: ['tabular-nums'],
  },
  headroomTrack: {
    height: 8,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    overflow: 'hidden',
  },
  headroomFill: {
    height: '100%',
    backgroundColor: Colors.emerald,
    borderRadius: Radii.pill,
  },
  headroomMetaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  headroomMetaText: {
    fontSize: 12,
    color: Colors.inkSecondary,
    fontVariant: ['tabular-nums'],
  },
  reserveBox: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
    borderRadius: Radii.sm,
    padding: Spacing.md,
  },
  reserveLabel: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.emerald,
  },
  reserveValue: {
    fontSize: 17,
    fontWeight: '700',
    color: Colors.emeraldDark,
    fontVariant: ['tabular-nums'],
    marginTop: 2,
  },
  whiskerTrack: {
    height: 12,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    justifyContent: 'center',
    paddingHorizontal: 4,
    position: 'relative',
  },
  whiskerBand: {
    height: 4,
    borderRadius: Radii.pill,
    backgroundColor: Colors.emeraldBorder,
  },
  whiskerMedianDot: {
    position: 'absolute',
    width: 12,
    height: 12,
    borderRadius: Radii.pill,
    backgroundColor: Colors.emerald,
    borderWidth: 2,
    borderColor: Colors.surface,
    marginLeft: -6,
  },
  forecastCols: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  forecastCol: {
    flex: 1,
    gap: 2,
  },
  forecastColCenter: {
    alignItems: 'center',
  },
  forecastTag: {
    fontSize: 11,
    fontWeight: '700',
    color: Colors.inkMuted,
    textTransform: 'uppercase',
  },
  forecastTax: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.inkPrimary,
    fontVariant: ['tabular-nums'],
  },
  forecastInc: {
    fontSize: 11,
    color: Colors.inkSecondary,
    fontVariant: ['tabular-nums'],
  },
  warnBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
    backgroundColor: Colors.amberSoft,
    borderWidth: 1,
    borderColor: Colors.amberBorder,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
  },
  warnText: {
    flex: 1,
    fontSize: 12,
    lineHeight: 17,
    color: Colors.amber,
    fontWeight: '500',
  },
  dualRow: {
    flexDirection: 'row',
    gap: Spacing.md,
  },
  halfCard: {
    flex: 1,
    gap: 8,
  },
  halfValue: {
    fontSize: 17,
    fontWeight: '700',
    color: Colors.inkPrimary,
    fontVariant: ['tabular-nums'],
  },
  shortcutRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  traceToggle: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  traceItem: {
    borderTopWidth: 1,
    borderTopColor: Colors.borderHairline,
    paddingTop: Spacing.sm,
    gap: 2,
  },
  traceHead: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: Spacing.sm,
  },
  traceLabel: {
    flex: 1,
    fontSize: 13,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  traceAmt: {
    fontSize: 13,
    fontWeight: '700',
    color: Colors.emerald,
    fontVariant: ['tabular-nums'],
  },
  traceRef: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  traceFormula: {
    fontSize: 11,
    color: Colors.inkSecondary,
    fontVariant: ['tabular-nums'],
  },
});
