import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Feather } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import type { AppTab } from '../lib/types';
import { Colors, Radii, Spacing } from '../theme/tokens';
import { hapticTick } from '../lib/haptics';

interface BottomDockProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  queueBadgeCount: number;
  alertsBadgeCount: number;
}

const TABS: Array<{
  id: AppTab;
  label: string;
  icon: keyof typeof Feather.glyphMap;
  isScanFocal?: boolean;
}> = [
  { id: 'status', label: 'Status', icon: 'bar-chart-2' },
  { id: 'queue', label: 'Queue', icon: 'layers' },
  { id: 'scan', label: 'Scan', icon: 'camera', isScanFocal: true },
  { id: 'alerts', label: 'Alerts', icon: 'bell' },
  { id: 'copilot', label: 'Assistant', icon: 'message-square' },
];

export function BottomDock({
  activeTab,
  onSelectTab,
  queueBadgeCount,
  alertsBadgeCount,
}: BottomDockProps) {
  const insets = useSafeAreaInsets();

  return (
    <View style={[styles.dock, { paddingBottom: Math.max(insets.bottom, Spacing.sm) }]}>
      {TABS.map((t) => {
        const active = activeTab === t.id;
        const badge =
          t.id === 'queue'
            ? queueBadgeCount
            : t.id === 'alerts'
              ? alertsBadgeCount
              : 0;

        if (t.isScanFocal) {
          return (
            <Pressable
              key={t.id}
              onPress={() => {
                void hapticTick();
                onSelectTab(t.id);
              }}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel="Scan document or pick file"
              style={({ pressed }) => [
                styles.scanWrap,
                pressed && { transform: [{ scale: 0.96 }] },
              ]}
            >
              <View style={[styles.scanButton, active && styles.scanButtonActive]}>
                <Feather name={t.icon} size={19} color={Colors.white} />
              </View>
              <Text style={[styles.label, active ? styles.labelActive : styles.labelScan]}>
                {t.label}
              </Text>
            </Pressable>
          );
        }

        return (
          <Pressable
            key={t.id}
            onPress={() => {
              void hapticTick();
              onSelectTab(t.id);
            }}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            style={({ pressed }) => [styles.tabItem, pressed && { opacity: 0.72 }]}
          >
            <View style={[styles.iconPill, active && styles.iconPillActive]}>
              <Feather
                name={t.icon}
                size={18}
                color={active ? Colors.emerald : Colors.inkMuted}
              />
              {badge > 0 ? (
                <View
                  style={[
                    styles.badgeDot,
                    { backgroundColor: t.id === 'alerts' ? Colors.crimson : Colors.amber },
                  ]}
                >
                  <Text style={styles.badgeText}>{badge > 9 ? '9+' : String(badge)}</Text>
                </View>
              ) : null}
            </View>
            <Text style={[styles.label, active && styles.labelActive]} numberOfLines={1}>
              {t.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  dock: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-around',
    backgroundColor: Colors.surface,
    borderTopWidth: 1,
    borderTopColor: Colors.borderHairline,
    paddingTop: Spacing.sm,
    paddingHorizontal: Spacing.sm,
  },
  tabItem: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 3,
    paddingVertical: 2,
  },
  iconPill: {
    position: 'relative',
    paddingHorizontal: 14,
    paddingVertical: 5,
    borderRadius: Radii.pill,
  },
  iconPillActive: {
    backgroundColor: Colors.emeraldSoft,
  },
  badgeDot: {
    position: 'absolute',
    top: -1,
    right: 6,
    minWidth: 16,
    height: 16,
    borderRadius: Radii.pill,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
    borderWidth: 1.5,
    borderColor: Colors.surface,
  },
  badgeText: {
    color: Colors.white,
    fontSize: 9,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
  },
  scanWrap: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 3,
    marginTop: -12,
  },
  scanButton: {
    width: 46,
    height: 46,
    borderRadius: Radii.pill,
    backgroundColor: Colors.emerald,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 2,
    borderColor: Colors.surface,
    elevation: 4,
  },
  scanButtonActive: {
    backgroundColor: Colors.emeraldDark,
    borderColor: Colors.emeraldBorder,
  },
  label: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  labelScan: {
    color: Colors.emerald,
  },
  labelActive: {
    color: Colors.emerald,
    fontWeight: '700',
  },
});
