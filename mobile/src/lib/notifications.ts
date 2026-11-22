import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';
import type { ComplianceEventOut } from './types';

export const COMPLIANCE_CHANNEL_ID = 'taxpilot-compliance';

let handlerConfigured = false;

export function configureForegroundNotifications(): void {
  if (handlerConfigured) return;
  handlerConfigured = true;
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
}

export async function ensureNotificationChannelAsync(): Promise<void> {
  configureForegroundNotifications();
  if (Platform.OS !== 'android') return;
  await Notifications.setNotificationChannelAsync(COMPLIANCE_CHANNEL_ID, {
    name: 'FBR Compliance Deadlines',
    description: 'Statutory FBR deadlines, Sec 147 quarters, PSEB renewals, and SBP 9471 alerts',
    importance: Notifications.AndroidImportance.HIGH,
    lightColor: '#0B5D45',
    enableVibrate: true,
    vibrationPattern: [0, 200, 120, 200],
    showBadge: true,
  });
}

export async function getNotificationPermissionStateAsync(): Promise<{
  granted: boolean;
  canAskAgain: boolean;
  status: string;
}> {
  const res = await Notifications.getPermissionsAsync();
  return {
    granted: res.granted,
    canAskAgain: res.canAskAgain,
    status: res.status,
  };
}

export async function requestNotificationPermissionAsync(): Promise<{
  granted: boolean;
  canAskAgain: boolean;
  status: string;
}> {
  await ensureNotificationChannelAsync();
  const current = await Notifications.getPermissionsAsync();
  if (current.granted) {
    return { granted: true, canAskAgain: current.canAskAgain, status: current.status };
  }
  const req = await Notifications.requestPermissionsAsync();
  return { granted: req.granted, canAskAgain: req.canAskAgain, status: req.status };
}

export async function scheduleComplianceRemindersAsync(
  events: ComplianceEventOut[],
): Promise<{ scheduled: number; urgentEvents: number }> {
  await ensureNotificationChannelAsync();
  const perm = await requestNotificationPermissionAsync();
  if (!perm.granted) {
    throw new Error('Android notification permission denied. Enable notifications in Android Settings.');
  }

  await Notifications.cancelAllScheduledNotificationsAsync();

  const openUrgent = events.filter(
    (ev) => ev.status === 'OPEN' && (ev.severity === 'CRITICAL' || ev.severity === 'HIGH' || ev.severity === 'MEDIUM'),
  );

  let scheduled = 0;
  const nowMs = Date.now();

  for (let i = 0; i < Math.min(openUrgent.length, 6); i++) {
    const ev = openUrgent[i];
    const targetMs = new Date(`${ev.due_date}T09:00:00`).getTime();
    const isFutureDay = Number.isFinite(targetMs) && targetMs > nowMs + 60_000;

    if (isFutureDay) {
      await Notifications.scheduleNotificationAsync({
        content: {
          title: `TaxPilot · ${ev.statutory_ref}`,
          body: `${ev.title} (due ${ev.due_date})`,
          data: { eventId: ev.id, eventKey: ev.event_key, taxYear: ev.tax_year },
        },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.DATE,
          date: new Date(targetMs),
          channelId: COMPLIANCE_CHANNEL_ID,
        },
      });
    } else {
      await Notifications.scheduleNotificationAsync({
        content: {
          title: `${ev.severity === 'CRITICAL' ? 'Action Required' : 'FBR Alert'} · ${ev.statutory_ref}`,
          body: ev.title,
          data: { eventId: ev.id, eventKey: ev.event_key, taxYear: ev.tax_year },
        },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
          seconds: 5 + i * 4,
          repeats: false,
          channelId: COMPLIANCE_CHANNEL_ID,
        },
      });
    }
    scheduled += 1;
  }

  return { scheduled, urgentEvents: openUrgent.length };
}

export async function sendImmediateAlertPreviewAsync(
  event?: ComplianceEventOut,
): Promise<string> {
  await ensureNotificationChannelAsync();
  const perm = await requestNotificationPermissionAsync();
  if (!perm.granted) {
    throw new Error('Android notification permission denied. Allow notifications to preview alerts.');
  }

  const title = event
    ? `TaxPilot · ${event.statutory_ref}`
    : 'TaxPilot · FBR Compliance Monitor Active';
  const body = event
    ? `${event.title} · Due ${event.due_date} (${event.days_until_due}d)`
    : 'Sec 147 advance tax & SBP e-PRC audit checks are live on Android.';

  return Notifications.scheduleNotificationAsync({
    content: {
      title,
      body,
      data: event ? { eventId: event.id, eventKey: event.event_key } : { source: 'preview' },
    },
    trigger: {
      type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
      seconds: 1,
      repeats: false,
      channelId: COMPLIANCE_CHANNEL_ID,
    },
  });
}
