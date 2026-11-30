import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { Feather } from '@expo/vector-icons';
import { apiFetch, type StoredSession } from '../lib/api';
import { formatShortDate, severityTone } from '../lib/format';
import { hapticSuccess, hapticTick, hapticWarning } from '../lib/haptics';
import {
  getNotificationPermissionStateAsync,
  requestNotificationPermissionAsync,
  scheduleComplianceRemindersAsync,
  sendImmediateAlertPreviewAsync,
} from '../lib/notifications';
import type {
  ComplianceCalendarResponse,
  ComplianceEventOut,
  TaxYear,
} from '../lib/types';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  SectionHeader,
} from '../components/UIPrimitives';

interface AlertsScreenProps {
  session: StoredSession;
  taxYear: TaxYear;
  refreshTrigger: number;
  onSessionUpdate: (s: StoredSession | null) => void;
  onUrgentCount?: (count: number) => void;
}

type AlertFilter = 'open' | 'urgent' | 'all' | 'done';

export function AlertsScreen({
  session,
  taxYear,
  refreshTrigger,
  onSessionUpdate,
  onUrgentCount,
}: AlertsScreenProps) {
  const [calendar, setCalendar] = useState<ComplianceCalendarResponse | null>(null);
  const [filter, setFilter] = useState<AlertFilter>('open');
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [permState, setPermState] = useState<{ granted: boolean; canAskAgain: boolean }>({
    granted: false,
    canAskAgain: true,
  });
  const [notifBanner, setNotifBanner] = useState<string | null>(null);
  const [scheduling, setScheduling] = useState(false);

  const checkNotifPermission = useCallback(async () => {
    try {
      const p = await getNotificationPermissionStateAsync();
      setPermState({ granted: p.granted, canAskAgain: p.canAskAgain });
    } catch {
      // ignore on unsupported environments
    }
  }, []);

  const loadCalendar = useCallback(
    async (isSync = false, signal?: AbortSignal) => {
      if (isSync) setSyncing(true);
      else setLoading(true);
      setError(null);

      try {
        const res = isSync
          ? await apiFetch<ComplianceCalendarResponse>(
              `/compliance/sync?tax_year=${taxYear}`,
              { method: 'POST', session, onSessionUpdate, signal },
            )
          : await apiFetch<ComplianceCalendarResponse>(
              `/compliance/calendar?tax_year=${taxYear}&refresh=true`,
              { session, onSessionUpdate, signal },
            );
        setCalendar(res);
        const urgentOpen = res.events.filter(
          (e) =>
            e.status === 'OPEN' &&
            (e.severity === 'CRITICAL' || e.severity === 'HIGH' || e.severity === 'MEDIUM'),
        ).length;
        onUrgentCount?.(urgentOpen);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load compliance calendar.');
      } finally {
        setLoading(false);
        setSyncing(false);
      }
    },
    [session, taxYear, onSessionUpdate, onUrgentCount],
  );

  useEffect(() => {
    void checkNotifPermission();
    const controller = new AbortController();
    void loadCalendar(false, controller.signal);
    return () => controller.abort();
  }, [loadCalendar, checkNotifPermission, refreshTrigger]);

  const filteredEvents = useMemo(() => {
    const list = calendar?.events ?? [];
    return list.filter((ev) => {
      if (filter === 'open') return ev.status === 'OPEN';
      if (filter === 'urgent') {
        return ev.status === 'OPEN' && (ev.severity === 'CRITICAL' || ev.severity === 'HIGH');
      }
      if (filter === 'done') return ev.status !== 'OPEN';
      return true;
    });
  }, [calendar, filter]);

  const handlePatchStatus = async (
    ev: ComplianceEventOut,
    status: 'OPEN' | 'COMPLETED' | 'DISMISSED',
  ) => {
    setBusyId(ev.id);
    setError(null);
    try {
      await apiFetch<ComplianceEventOut>(`/compliance/events/${ev.id}`, {
        method: 'PATCH',
        session,
        onSessionUpdate,
        body: { status },
      });
      await hapticSuccess();
      await loadCalendar(false);
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Failed to update compliance status.');
    } finally {
      setBusyId(null);
    }
  };

  const handleScheduleAll = async () => {
    if (!calendar) return;
    setScheduling(true);
    setNotifBanner(null);
    setError(null);
    try {
      const res = await scheduleComplianceRemindersAsync(calendar.events);
      await checkNotifPermission();
      await hapticSuccess();
      setNotifBanner(
        res.scheduled > 0
          ? `Scheduled ${res.scheduled} notification reminder${res.scheduled === 1 ? '' : 's'}.`
          : 'No open Critical/High/Medium events require scheduling.',
      );
    } catch (err) {
      await checkNotifPermission();
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Could not schedule notifications.');
    } finally {
      setScheduling(false);
    }
  };

  const handleTestNotification = async () => {
    setScheduling(true);
    setNotifBanner(null);
    setError(null);
    try {
      const topEv = calendar?.events.find((e) => e.status === 'OPEN');
      await sendImmediateAlertPreviewAsync(topEv);
      await checkNotifPermission();
      await hapticSuccess();
      setNotifBanner('Test notification sent.');
    } catch (err) {
      await checkNotifPermission();
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Notification permission required.');
    } finally {
      setScheduling(false);
    }
  };

  if (loading && !calendar) {
    return (
      <View style={styles.centerState}>
        <ActivityIndicator size="large" color={Colors.emerald} />
        <Text style={styles.loadingText}>Loading deadlines...</Text>
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl
          refreshing={syncing}
          onRefresh={() => void loadCalendar(true)}
          tintColor={Colors.emerald}
          colors={[Colors.emerald]}
        />
      }
    >
      {error ? <ErrorBanner message={error} onRetry={() => void loadCalendar(false)} /> : null}

      {calendar ? (
        <View style={styles.summaryRow}>
          <Card style={styles.sumTile}>
            <Text style={Typography.eyebrow}>Open</Text>
            <Text style={styles.sumVal}>{calendar.summary.open_count}</Text>
          </Card>
          <Card style={styles.sumTile}>
            <Text style={Typography.eyebrow}>Critical</Text>
            <Text
              style={[
                styles.sumVal,
                { color: calendar.summary.critical_count > 0 ? Colors.crimson : Colors.emerald },
              ]}
            >
              {calendar.summary.critical_count}
            </Text>
          </Card>
          <Card style={styles.sumTile}>
            <Text style={Typography.eyebrow}>Resolved</Text>
            <Text style={[styles.sumVal, { color: Colors.emerald }]}>
              {calendar.summary.completed_count + calendar.summary.resolved_count}
            </Text>
          </Card>
        </View>
      ) : null}

      <Card style={{ gap: Spacing.md }}>
        <SectionHeader
          eyebrow="Reminders"
          title="Deadline Notifications"
          right={
            <Badge
              label={permState.granted ? 'Enabled' : 'Permission Needed'}
              tone={permState.granted ? 'emerald' : 'amber'}
              icon={permState.granted ? 'bell' : 'bell-off'}
            />
          }
        />
        <Text style={styles.notifSub}>
          Get reminders for your FBR Sep 30 return, quarterly advance tax installments, and PSEB renewal.
        </Text>
        <View style={styles.notifBtnRow}>
          <Button
            label="Test Alert Now"
            icon="bell"
            compact
            loading={scheduling}
            onPress={() => void handleTestNotification()}
            style={{ flex: 1 }}
          />
          <Button
            label="Schedule Reminders"
            icon="clock"
            variant="secondary"
            compact
            loading={scheduling}
            onPress={() => void handleScheduleAll()}
            style={{ flex: 1 }}
          />
        </View>
        {!permState.granted && !permState.canAskAgain ? (
          <Button
            label="Enable Notifications in Android Settings"
            icon="settings"
            variant="ghost"
            compact
            onPress={() => void Linking.openSettings()}
          />
        ) : null}
        {!permState.granted && permState.canAskAgain ? (
          <Pressable
            onPress={() => void requestNotificationPermissionAsync().then(() => void checkNotifPermission())}
          >
            <Text style={styles.permLink}>Tap to request notification permission prompt</Text>
          </Pressable>
        ) : null}
        {notifBanner ? (
          <View style={styles.okBox}>
            <Feather name="check-circle" size={14} color={Colors.emerald} />
            <Text style={styles.okText}>{notifBanner}</Text>
          </View>
        ) : null}
      </Card>

      <View style={styles.filterHeader}>
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.filterRow}
        >
          {(
            [
              ['open', `Open (${calendar?.summary.open_count ?? 0})`],
              ['urgent', 'Critical & High'],
              ['all', `All (${calendar?.summary.total_events ?? 0})`],
              ['done', 'Completed / Dismissed'],
            ] as Array<[AlertFilter, string]>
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

        <Button
          label="Sync"
          icon="refresh-cw"
          variant="secondary"
          compact
          loading={syncing}
          onPress={() => void loadCalendar(true)}
        />
      </View>

      {filteredEvents.length === 0 ? (
        <EmptyState
          icon="check-circle"
          title="No alerts in this view"
          subtitle="All statutory milestones in this filter are satisfied or resolved."
        />
      ) : (
        filteredEvents.map((ev) => {
          const tone = severityTone(ev.severity);
          const railColor =
            tone === 'crimson'
              ? Colors.crimson
              : tone === 'amber'
                ? Colors.amber
                : Colors.emerald;
          const isOpen = ev.status === 'OPEN';
          const isBusy = busyId === ev.id;
          const reason =
            typeof ev.metadata_json?.reason === 'string'
              ? ev.metadata_json.reason
              : typeof ev.metadata_json?.detail === 'string'
                ? ev.metadata_json.detail
                : null;

          const isCovered = ev.metadata_json?.covered_by_recorded_payments === true;
          const isSettled = ev.status === 'RESOLVED' || ev.status === 'COMPLETED' || isCovered;

          return (
            <Card key={ev.id} style={styles.eventCard}>
              <View style={[styles.severityRail, { backgroundColor: railColor }]} />
              <View style={styles.eventBody}>
                <View style={styles.eventTop}>
                  <Badge label={ev.severity} tone={tone} />
                  <Badge label={ev.statutory_ref} tone="slate" />
                  <Badge
                    label={
                      isSettled
                        ? isCovered
                          ? 'Covered'
                          : 'Settled'
                        : ev.days_until_due < 0
                          ? `${Math.abs(ev.days_until_due)}d overdue`
                          : `${ev.days_until_due}d left`
                    }
                    tone={isSettled ? 'emerald' : ev.days_until_due < 0 ? 'crimson' : 'neutral'}
                  />
                </View>

                <Text style={styles.eventTitle}>{ev.title}</Text>
                <Text style={styles.eventDue}>
                  Due {formatShortDate(ev.due_date)} · Status: {ev.status}
                </Text>
                {reason ? <Text style={styles.eventReason}>{reason}</Text> : null}

                <View style={styles.eventActions}>
                  {isOpen ? (
                    <>
                      <Button
                        label="Mark Done"
                        icon="check"
                        compact
                        loading={isBusy}
                        onPress={() => void handlePatchStatus(ev, 'COMPLETED')}
                        style={{ flex: 1 }}
                      />
                      <Button
                        label="Dismiss"
                        variant="secondary"
                        compact
                        disabled={isBusy}
                        onPress={() => void handlePatchStatus(ev, 'DISMISSED')}
                      />
                    </>
                  ) : ev.status !== 'RESOLVED' ? (
                    <Button
                      label="Reopen Alert"
                      icon="rotate-ccw"
                      variant="secondary"
                      compact
                      loading={isBusy}
                      onPress={() => void handlePatchStatus(ev, 'OPEN')}
                    />
                  ) : null}
                </View>
              </View>
            </Card>
          );
        })
      )}
    </ScrollView>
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
  summaryRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  sumTile: {
    flex: 1,
    padding: Spacing.md,
    gap: 4,
  },
  sumVal: {
    fontSize: 20,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
    color: Colors.inkPrimary,
  },
  notifSub: {
    fontSize: 12,
    lineHeight: 18,
    color: Colors.inkSecondary,
  },
  notifBtnRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  permLink: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.emerald,
  },
  okBox: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
  },
  okText: {
    flex: 1,
    fontSize: 12,
    fontWeight: '600',
    color: Colors.emerald,
  },
  filterHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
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
  },
  filterTextActive: {
    color: Colors.white,
  },
  eventCard: {
    flexDirection: 'row',
    padding: 0,
    overflow: 'hidden',
  },
  severityRail: {
    width: 4,
  },
  eventBody: {
    flex: 1,
    padding: Spacing.base,
    gap: Spacing.sm,
  },
  eventTop: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
  },
  eventTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.inkPrimary,
    lineHeight: 20,
  },
  eventDue: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkMuted,
    fontVariant: ['tabular-nums'],
  },
  eventReason: {
    fontSize: 12,
    lineHeight: 17,
    color: Colors.inkSecondary,
  },
  eventActions: {
    flexDirection: 'row',
    gap: Spacing.sm,
    marginTop: 2,
  },
});
