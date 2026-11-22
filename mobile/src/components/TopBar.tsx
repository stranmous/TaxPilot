import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Feather } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import type { TaxYear } from '../lib/types';
import { Colors, Radii, Spacing } from '../theme/tokens';
import { hapticTick } from '../lib/haptics';

interface TopBarProps {
  title: string;
  subtitle: string;
  userName: string;
  taxYear: TaxYear;
  onChangeTaxYear: (year: TaxYear) => void;
  onOpenAccount: () => void;
}

export function TopBar({
  title,
  subtitle,
  userName,
  taxYear,
  onChangeTaxYear,
  onOpenAccount,
}: TopBarProps) {
  const insets = useSafeAreaInsets();
  const initials = userName
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('') || 'TP';

  return (
    <View style={[styles.wrap, { paddingTop: Math.max(insets.top, Spacing.md) + 4 }]}>
      <View style={styles.row}>
        <Pressable
          onPress={() => {
            void hapticTick();
            onOpenAccount();
          }}
          accessibilityLabel="Open taxpayer account and quick persona switcher"
          style={({ pressed }) => [styles.brandCluster, pressed && { opacity: 0.78 }]}
        >
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{initials}</Text>
          </View>
          <View style={{ flexShrink: 1 }}>
            <Text style={styles.kicker} numberOfLines={1}>
              {subtitle}
            </Text>
            <View style={styles.titleRow}>
              <Text style={styles.title} numberOfLines={1}>
                {title}
              </Text>
              <Feather name="chevron-down" size={14} color={Colors.inkMuted} />
            </View>
          </View>
        </Pressable>

        <View style={styles.yearSwitch}>
          {([2026, 2027] as TaxYear[]).map((yr) => {
            const active = yr === taxYear;
            const shortLabel = yr === 2026 ? 'TY26' : 'TY27';
            return (
              <Pressable
                key={yr}
                onPress={() => {
                  if (!active) {
                    void hapticTick();
                    onChangeTaxYear(yr);
                  }
                }}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
                style={[styles.yearPill, active && styles.yearPillActive]}
              >
                <Text style={[styles.yearText, active && styles.yearTextActive]}>
                  {shortLabel}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    backgroundColor: Colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: Colors.borderHairline,
    paddingHorizontal: Spacing.base,
    paddingBottom: Spacing.md,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  brandCluster: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    minWidth: 0,
  },
  avatar: {
    width: 36,
    height: 36,
    borderRadius: Radii.sm,
    backgroundColor: Colors.emerald,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    color: Colors.white,
    fontSize: 13,
    fontWeight: '700',
    letterSpacing: 0.4,
  },
  kicker: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.inkMuted,
    letterSpacing: 0.4,
    textTransform: 'uppercase',
  },
  titleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
  },
  title: {
    fontSize: 16,
    fontWeight: '700',
    color: Colors.inkPrimary,
    letterSpacing: -0.2,
  },
  yearSwitch: {
    flexDirection: 'row',
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    padding: 3,
    gap: 2,
  },
  yearPill: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 6,
  },
  yearPillActive: {
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
  },
  yearText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkMuted,
    fontVariant: ['tabular-nums'],
  },
  yearTextActive: {
    color: Colors.emerald,
    fontWeight: '700',
  },
});
