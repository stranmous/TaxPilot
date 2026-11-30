import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { Feather } from '@expo/vector-icons';
import { apiFetch, type StoredSession } from '../lib/api';
import {
  TAX_CATEGORIES,
  formatCompactPkr,
  formatOcrStatus,
  formatPkr,
  formatShortDate,
  formatTaxSection,
  getCategoryLabel,
  toNum,
} from '../lib/format';
import { hapticSuccess, hapticTick, hapticWarning } from '../lib/haptics';
import type {
  DocumentOut,
  TaxCategory,
  TaxYear,
  TransactionOut,
  TransactionSummaryOut,
} from '../lib/types';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import {
  Badge,
  Button,
  Card,
  ConfidenceMeter,
  EmptyState,
  ErrorBanner,
  SheetModal,
} from '../components/UIPrimitives';

interface QueueScreenProps {
  session: StoredSession;
  taxYear: TaxYear;
  refreshTrigger: number;
  onSessionUpdate: (s: StoredSession | null) => void;
  onDataMutated: () => void;
  onSummaryCount?: (needsReview: number) => void;
}

type QueueFilter = 'review' | 'all' | 'unmatched_fx' | 'credit' | 'debit';

export function QueueScreen({
  session,
  taxYear,
  refreshTrigger,
  onSessionUpdate,
  onDataMutated,
  onSummaryCount,
}: QueueScreenProps) {
  const [txs, setTxs] = useState<TransactionOut[]>([]);
  const [summary, setSummary] = useState<TransactionSummaryOut | null>(null);
  const [prcDocs, setPrcDocs] = useState<DocumentOut[]>([]);
  const [filter, setFilter] = useState<QueueFilter>('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [editingTx, setEditingTx] = useState<TransactionOut | null>(null);
  const [selectedCategory, setSelectedCategory] = useState<TaxCategory>('BUSINESS_EXPENSE');
  const [selectedPrcId, setSelectedPrcId] = useState<string | null>(null);

  const loadData = useCallback(
    async (isPull = false, signal?: AbortSignal) => {
      if (isPull) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const [txRes, sumRes, docRes] = await Promise.all([
          apiFetch<TransactionOut[]>(`/transactions?tax_year=${taxYear}&limit=250`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<TransactionSummaryOut>(`/transactions/summary?tax_year=${taxYear}`, {
            session,
            onSessionUpdate,
            signal,
          }),
          apiFetch<DocumentOut[]>(`/documents?tax_year=${taxYear}&doc_type=PRC`, {
            session,
            onSessionUpdate,
            signal,
          }),
        ]);
        setTxs(txRes);
        setSummary(sumRes);
        setPrcDocs(docRes);
        onSummaryCount?.(sumRes.needs_review_count);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load transaction queue.');
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [session, taxYear, onSessionUpdate, onSummaryCount],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadData(false, controller.signal);
    return () => controller.abort();
  }, [loadData, refreshTrigger]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return txs.filter((tx) => {
      if (filter === 'review' && !tx.needs_review) return false;
      if (filter === 'unmatched_fx') {
        if (tx.effective_category !== 'IT_EXPORT_FX_154A' || tx.linked_prc_doc_id) return false;
      }
      if (filter === 'credit' && tx.direction !== 'CREDIT') return false;
      if (filter === 'debit' && tx.direction !== 'DEBIT') return false;
      if (q) {
        const hay = `${tx.raw_narration} ${tx.bank_or_wallet} ${tx.tax_section}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [txs, filter, search]);

  const handleConfirmPredicted = async (tx: TransactionOut) => {
    const cat = (tx.user_confirmed_category || tx.predicted_category || 'PERSONAL_LIVING_EXPENSE') as TaxCategory;
    setBusyId(tx.id);
    setError(null);
    try {
      await apiFetch<TransactionOut>(`/transactions/${tx.id}`, {
        method: 'PATCH',
        session,
        onSessionUpdate,
        body: { user_confirmed_category: cat },
      });
      await hapticSuccess();
      onDataMutated();
      await loadData(false);
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Failed to confirm category.');
    } finally {
      setBusyId(null);
    }
  };

  const openEditor = (tx: TransactionOut) => {
    void hapticTick();
    setEditingTx(tx);
    setSelectedCategory(
      ((tx.user_confirmed_category || tx.predicted_category || 'PERSONAL_LIVING_EXPENSE') as TaxCategory),
    );
    setSelectedPrcId(tx.linked_prc_doc_id);
  };

  const handleSaveEditor = async () => {
    if (!editingTx) return;
    setBusyId(editingTx.id);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        user_confirmed_category: selectedCategory,
      };
      if (selectedPrcId) {
        body.linked_prc_doc_id = selectedPrcId;
      }
      await apiFetch<TransactionOut>(`/transactions/${editingTx.id}`, {
        method: 'PATCH',
        session,
        onSessionUpdate,
        body,
      });
      await hapticSuccess();
      setEditingTx(null);
      onDataMutated();
      await loadData(false);
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Failed to update transaction.');
    } finally {
      setBusyId(null);
    }
  };

  if (loading && !summary) {
    return (
      <View style={styles.centerState}>
        <ActivityIndicator size="large" color={Colors.emerald} />
        <Text style={styles.loadingText}>Loading transactions...</Text>
      </View>
    );
  }

  return (
    <View style={styles.screen}>
      <ScrollView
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
        {error ? <ErrorBanner message={error} onRetry={() => void loadData(false)} /> : null}

        {summary ? (
          <View style={styles.kpiRow}>
            <Card style={styles.kpiTile}>
              <Text style={Typography.eyebrow}>Review</Text>
              <Text
                style={[
                  styles.kpiVal,
                  { color: summary.needs_review_count > 0 ? Colors.amber : Colors.emerald },
                ]}
              >
                {summary.needs_review_count}
              </Text>
            </Card>
            <Card style={styles.kpiTile}>
              <Text style={Typography.eyebrow}>Unmatched FX</Text>
              <Text
                style={[
                  styles.kpiVal,
                  { color: summary.unmatched_fx_export_count > 0 ? Colors.crimson : Colors.inkPrimary },
                ]}
              >
                {summary.unmatched_fx_export_count}
              </Text>
            </Card>
            <Card style={styles.kpiTile}>
              <Text style={Typography.eyebrow}>WHT Recorded</Text>
              <Text style={[styles.kpiVal, { color: Colors.emerald }]}>
                {formatCompactPkr(summary.total_wht_recorded_pkr)}
              </Text>
            </Card>
          </View>
        ) : null}

        <View style={styles.searchBox}>
          <Feather name="search" size={16} color={Colors.inkMuted} />
          <TextInput
            value={search}
            onChangeText={setSearch}
            placeholder="Filter narration, bank, or tax section..."
            placeholderTextColor={Colors.inkMuted}
            style={styles.searchInput}
          />
          {search ? (
            <Pressable onPress={() => setSearch('')}>
              <Feather name="x-circle" size={16} color={Colors.inkMuted} />
            </Pressable>
          ) : null}
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.filterRow}
        >
          {(
            [
              ['all', `All (${txs.length})`],
              ['review', `Needs Review (${summary?.needs_review_count ?? 0})`],
              ['unmatched_fx', `Unmatched FX (${summary?.unmatched_fx_export_count ?? 0})`],
              ['credit', 'Credits'],
              ['debit', 'Debits'],
            ] as Array<[QueueFilter, string]>
          ).map(([key, label]) => {
            const active = filter === key;
            return (
              <Pressable
                key={key}
                onPress={() => {
                  void hapticTick();
                  setFilter(key);
                }}
                style={[styles.filterPill, active && styles.filterPillActive]}
              >
                <Text style={[styles.filterText, active && styles.filterTextActive]}>
                  {label}
                </Text>
              </Pressable>
            );
          })}
        </ScrollView>

        {filtered.length === 0 ? (
          <EmptyState
            icon="check-circle"
            title="No matching transactions"
            subtitle={
              filter === 'review'
                ? 'All transactions have been reviewed for this tax year.'
                : 'Try clearing filters or scan a bank CSV or WHT receipt.'
            }
            action={
              filter !== 'all' || search ? (
                <Button
                  label="Show All Transactions"
                  variant="secondary"
                  compact
                  onPress={() => {
                    setFilter('all');
                    setSearch('');
                  }}
                />
              ) : undefined
            }
          />
        ) : (
          filtered.map((tx) => {
            const isCredit = tx.direction === 'CREDIT';
            const confirmed = Boolean(tx.user_confirmed_category);
            const isExport = tx.effective_category === 'IT_EXPORT_FX_154A';
            const isBusy = busyId === tx.id;

            return (
              <Card key={tx.id} style={styles.txCard}>
                <View style={styles.txTopRow}>
                  <View style={styles.txMetaCluster}>
                    <View
                      style={[
                        styles.dirBar,
                        { backgroundColor: isCredit ? Colors.emerald : Colors.borderStrong },
                      ]}
                    />
                    <Text style={styles.txMetaText}>
                      {formatShortDate(tx.tx_date)} · {tx.bank_or_wallet}
                    </Text>
                  </View>
                  <Text
                    style={[
                      styles.txAmount,
                      { color: isCredit ? Colors.emerald : Colors.inkPrimary },
                    ]}
                  >
                    {isCredit ? '+' : '−'} {formatPkr(tx.amount_pkr)}
                  </Text>
                </View>

                <Text style={styles.txNarration}>{tx.raw_narration}</Text>

                <View style={styles.txBadgesRow}>
                  <Badge
                    label={getCategoryLabel(tx.effective_category)}
                    tone={confirmed ? 'emerald' : tx.needs_review ? 'amber' : 'slate'}
                    icon={confirmed ? 'check' : undefined}
                  />
                  <Badge label={formatTaxSection(tx.tax_section)} tone="neutral" />
                  {toNum(tx.wht_amount_pkr) > 0 ? (
                    <Badge label={`WHT ${formatCompactPkr(tx.wht_amount_pkr)}`} tone="emerald" />
                  ) : null}
                  {tx.sbp_purpose_code === '9471' ? (
                    <Badge label="SBP 9471 Trap" tone="crimson" icon="alert-circle" />
                  ) : null}
                  {isExport ? (
                    <Badge
                      label={tx.linked_prc_doc_id ? 'e-PRC Linked' : 'Missing e-PRC'}
                      tone={tx.linked_prc_doc_id ? 'emerald' : 'amber'}
                      icon="link"
                    />
                  ) : null}
                </View>

                <ConfidenceMeter
                  value={tx.prediction_confidence}
                  label={confirmed ? 'Taxpayer Confirmed' : 'Category Confidence'}
                />

                <View style={styles.txActionsRow}>
                  {!confirmed ? (
                    <Button
                      label="Confirm"
                      icon="check"
                      compact
                      loading={isBusy}
                      onPress={() => void handleConfirmPredicted(tx)}
                      style={{ flex: 1 }}
                    />
                  ) : null}
                  <Button
                    label={isExport ? 'Reclassify / Link e-PRC' : 'Change Category'}
                    icon="sliders"
                    variant="secondary"
                    compact
                    disabled={isBusy}
                    onPress={() => openEditor(tx)}
                    style={{ flex: 1 }}
                  />
                </View>
              </Card>
            );
          })
        )}
      </ScrollView>

      <SheetModal
        visible={editingTx !== null}
        onClose={() => setEditingTx(null)}
        eyebrow="Edit Category"
        title={editingTx ? formatPkr(editingTx.amount_pkr) : 'Edit Transaction'}
      >
        {editingTx ? (
          <View style={{ gap: Spacing.md }}>
            <Text style={styles.sheetNarration}>{editingTx.raw_narration}</Text>

            <View style={{ gap: Spacing.xs }}>
              <Text style={Typography.eyebrow}>Select FBR Category</Text>
              <View style={styles.catGrid}>
                {TAX_CATEGORIES.map((cat) => {
                  const active = selectedCategory === cat.value;
                  return (
                    <Pressable
                      key={cat.value}
                      onPress={() => {
                        void hapticTick();
                        setSelectedCategory(cat.value);
                      }}
                      style={[styles.catChip, active && styles.catChipActive]}
                    >
                      <Text style={[styles.catTitle, active && { color: Colors.emerald }]}>
                        {cat.label}
                      </Text>
                      <Text style={styles.catSec}>{cat.section}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>

            {prcDocs.length > 0 ? (
              <View style={{ gap: Spacing.xs }}>
                <Text style={Typography.eyebrow}>Link Bank e-PRC (§154A Evidence)</Text>
                {prcDocs.map((doc) => {
                  const chosen = selectedPrcId === doc.id;
                  return (
                    <Pressable
                      key={doc.id}
                      onPress={() => {
                        void hapticTick();
                        setSelectedPrcId(chosen ? null : doc.id);
                      }}
                      style={[styles.prcRow, chosen && styles.prcRowActive]}
                    >
                      <Feather
                        name={chosen ? 'check-square' : 'square'}
                        size={16}
                        color={chosen ? Colors.emerald : Colors.inkMuted}
                      />
                      <View style={{ flex: 1 }}>
                        <Text style={styles.prcTitle} numberOfLines={1}>
                          {doc.original_filename}
                        </Text>
                        <Text style={styles.prcSub}>
                          {formatOcrStatus(doc.ocr_status)} · Confidence {Math.round((doc.overall_confidence ?? 0) * 100)}%
                        </Text>
                      </View>
                    </Pressable>
                  );
                })}
              </View>
            ) : null}

            <Button
              label="Save Classification & Recalculate"
              icon="check-circle"
              loading={busyId === editingTx.id}
              onPress={() => void handleSaveEditor()}
            />
          </View>
        ) : null}
      </SheetModal>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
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
  kpiRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  kpiTile: {
    flex: 1,
    padding: Spacing.md,
    gap: 4,
  },
  kpiVal: {
    fontSize: 17,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
    color: Colors.inkPrimary,
  },
  searchBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.md,
    paddingVertical: 8,
  },
  searchInput: {
    flex: 1,
    fontSize: 14,
    color: Colors.inkPrimary,
    paddingVertical: 2,
  },
  filterRow: {
    gap: Spacing.xs,
    paddingVertical: 2,
  },
  filterPill: {
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
  },
  filterPillActive: {
    backgroundColor: Colors.emerald,
    borderColor: Colors.emerald,
  },
  filterText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
    fontVariant: ['tabular-nums'],
  },
  filterTextActive: {
    color: Colors.white,
  },
  txCard: {
    gap: Spacing.sm,
  },
  txTopRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  txMetaCluster: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    flex: 1,
  },
  dirBar: {
    width: 3,
    height: 14,
    borderRadius: 2,
  },
  txMetaText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkMuted,
    fontVariant: ['tabular-nums'],
  },
  txAmount: {
    fontSize: 15,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
  },
  txNarration: {
    fontSize: 13,
    lineHeight: 19,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  txBadgesRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
  },
  txActionsRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
    marginTop: 2,
  },
  sheetNarration: {
    fontSize: 13,
    lineHeight: 18,
    color: Colors.inkSecondary,
    backgroundColor: Colors.surfaceSubtle,
    padding: Spacing.md,
    borderRadius: Radii.sm,
  },
  catGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.sm,
  },
  catChip: {
    width: '48%',
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
    gap: 2,
  },
  catChipActive: {
    backgroundColor: Colors.emeraldSoft,
    borderColor: Colors.emerald,
  },
  catTitle: {
    fontSize: 12,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  catSec: {
    fontSize: 11,
    color: Colors.inkMuted,
  },
  prcRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
  },
  prcRowActive: {
    backgroundColor: Colors.emeraldSoft,
    borderColor: Colors.emerald,
  },
  prcTitle: {
    fontSize: 13,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  prcSub: {
    fontSize: 11,
    color: Colors.inkMuted,
  },
});
