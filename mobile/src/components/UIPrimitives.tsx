import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { Feather } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import { hapticLight } from '../lib/haptics';

export type BadgeTone = 'emerald' | 'amber' | 'crimson' | 'slate' | 'neutral';

const BADGE_STYLES: Record<BadgeTone, { bg: string; border: string; ink: string }> = {
  emerald: { bg: Colors.emeraldSoft, border: Colors.emeraldBorder, ink: Colors.emerald },
  amber: { bg: Colors.amberSoft, border: Colors.amberBorder, ink: Colors.amber },
  crimson: { bg: Colors.crimsonSoft, border: Colors.crimsonBorder, ink: Colors.crimson },
  slate: { bg: Colors.slateSoft, border: Colors.slateBorder, ink: Colors.slate },
  neutral: { bg: Colors.surfaceSubtle, border: Colors.borderHairline, ink: Colors.inkSecondary },
};

export function Card({
  children,
  style,
}: {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function SectionHeader({
  eyebrow,
  title,
  right,
}: {
  eyebrow?: string;
  title: string;
  right?: ReactNode;
}) {
  return (
    <View style={styles.sectionHeader}>
      <View style={styles.sectionTitleWrap}>
        {eyebrow ? <Text style={Typography.eyebrow}>{eyebrow}</Text> : null}
        <Text style={Typography.sectionTitle}>{title}</Text>
      </View>
      {right ? <View>{right}</View> : null}
    </View>
  );
}

export function Badge({
  label,
  tone = 'neutral',
  icon,
}: {
  label: string;
  tone?: BadgeTone;
  icon?: keyof typeof Feather.glyphMap;
}) {
  const palette = BADGE_STYLES[tone];
  return (
    <View
      style={[
        styles.badge,
        { backgroundColor: palette.bg, borderColor: palette.border },
      ]}
    >
      {icon ? <Feather name={icon} size={11} color={palette.ink} /> : null}
      <Text style={[styles.badgeText, { color: palette.ink }]} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

export function Button({
  label,
  onPress,
  variant = 'primary',
  icon,
  loading = false,
  disabled = false,
  compact = false,
  style,
}: {
  label: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  icon?: keyof typeof Feather.glyphMap;
  loading?: boolean;
  disabled?: boolean;
  compact?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const isDisabled = disabled || loading;

  const variantStyle =
    variant === 'primary'
      ? styles.btnPrimary
      : variant === 'secondary'
        ? styles.btnSecondary
        : variant === 'danger'
          ? styles.btnDanger
          : styles.btnGhost;

  const inkColor =
    variant === 'primary' || variant === 'danger'
      ? Colors.white
      : variant === 'ghost'
        ? Colors.emerald
        : Colors.inkPrimary;

  return (
    <Pressable
      onPress={() => {
        if (!isDisabled) {
          void hapticLight();
          onPress();
        }
      }}
      disabled={isDisabled}
      style={({ pressed }) => [
        styles.btnBase,
        compact && styles.btnCompact,
        variantStyle,
        isDisabled && styles.btnDisabled,
        pressed && !isDisabled && styles.btnPressed,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator size="small" color={inkColor} />
      ) : icon ? (
        <Feather name={icon} size={compact ? 14 : 16} color={inkColor} />
      ) : null}
      <Text
        style={[
          styles.btnLabel,
          compact && styles.btnLabelCompact,
          { color: inkColor },
        ]}
        numberOfLines={1}
      >
        {label}
      </Text>
    </Pressable>
  );
}

export function ErrorBanner({
  message,
  onRetry,
  onDismiss,
}: {
  message: string;
  onRetry?: () => void;
  onDismiss?: () => void;
}) {
  return (
    <View style={styles.errorBanner}>
      <View style={styles.errorRow}>
        <Feather name="alert-triangle" size={16} color={Colors.crimson} style={{ marginTop: 2 }} />
        <Text style={styles.errorText}>{message}</Text>
      </View>
      {onRetry || onDismiss ? (
        <View style={styles.errorActions}>
          {onRetry ? (
            <Button label="Retry" icon="refresh-cw" variant="secondary" compact onPress={onRetry} />
          ) : null}
          {onDismiss ? (
            <Button label="Dismiss" variant="ghost" compact onPress={onDismiss} />
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

export function EmptyState({
  icon,
  title,
  subtitle,
  action,
}: {
  icon: keyof typeof Feather.glyphMap;
  title: string;
  subtitle: string;
  action?: ReactNode;
}) {
  return (
    <Card style={styles.emptyCard}>
      <View style={styles.emptyIconCircle}>
        <Feather name={icon} size={22} color={Colors.emerald} />
      </View>
      <Text style={styles.emptyTitle}>{title}</Text>
      <Text style={styles.emptySubtitle}>{subtitle}</Text>
      {action ? <View style={{ marginTop: Spacing.md }}>{action}</View> : null}
    </Card>
  );
}

export function ConfidenceMeter({
  value,
  label,
}: {
  value: number | null | undefined;
  label?: string;
}) {
  const pct = Math.max(0, Math.min(100, Math.round((value ?? 0) * 100)));
  const fill = pct >= 85 ? Colors.emerald : pct >= 70 ? Colors.amber : Colors.crimson;

  return (
    <View style={styles.meterWrap}>
      {label ? (
        <View style={styles.meterLabelRow}>
          <Text style={styles.meterLabel}>{label}</Text>
          <Text style={[styles.meterPct, { color: fill }]}>{pct}%</Text>
        </View>
      ) : null}
      <View style={styles.meterTrack}>
        <View style={[styles.meterFill, { width: `${pct}%`, backgroundColor: fill }]} />
      </View>
    </View>
  );
}

export function SheetModal({
  visible,
  onClose,
  title,
  eyebrow,
  children,
}: {
  visible: boolean;
  onClose: () => void;
  title: string;
  eyebrow?: string;
  children: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      statusBarTranslucent
      onRequestClose={onClose}
    >
      <View style={styles.sheetBackdrop}>
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} />
        <View style={[styles.sheetContainer, { paddingBottom: Math.max(insets.bottom, Spacing.base) }]}>
          <View style={styles.sheetHandle} />
          <View style={styles.sheetHeader}>
            <View style={{ flex: 1 }}>
              {eyebrow ? <Text style={Typography.eyebrow}>{eyebrow}</Text> : null}
              <Text style={styles.sheetTitle}>{title}</Text>
            </View>
            <Pressable
              onPress={onClose}
              accessibilityLabel="Close sheet"
              style={({ pressed }) => [styles.sheetCloseBtn, pressed && { opacity: 0.65 }]}
            >
              <Feather name="x" size={18} color={Colors.inkSecondary} />
            </Pressable>
          </View>
          <ScrollView
            style={styles.sheetScroll}
            contentContainerStyle={{ paddingBottom: Spacing.md }}
            showsVerticalScrollIndicator={false}
          >
            {children}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: Colors.surface,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    padding: Spacing.base,
  },
  sectionHeader: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    marginBottom: Spacing.sm,
  },
  sectionTitleWrap: {
    flex: 1,
    gap: 2,
  },
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: Radii.pill,
    borderWidth: 1,
    alignSelf: 'flex-start',
  },
  badgeText: {
    fontSize: 11,
    fontWeight: '600',
    fontVariant: ['tabular-nums'],
  },
  btnBase: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.base,
    paddingVertical: 11,
    minHeight: 42,
  },
  btnCompact: {
    paddingHorizontal: Spacing.md,
    paddingVertical: 7,
    minHeight: 34,
  },
  btnPrimary: {
    backgroundColor: Colors.emerald,
  },
  btnSecondary: {
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderStrong,
  },
  btnDanger: {
    backgroundColor: Colors.crimson,
  },
  btnGhost: {
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
  },
  btnDisabled: {
    opacity: 0.52,
  },
  btnPressed: {
    opacity: 0.85,
  },
  btnLabel: {
    fontSize: 14,
    fontWeight: '600',
  },
  btnLabelCompact: {
    fontSize: 12,
  },
  errorBanner: {
    backgroundColor: Colors.crimsonSoft,
    borderWidth: 1,
    borderColor: Colors.crimsonBorder,
    borderRadius: Radii.md,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  errorRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
  },
  errorText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    color: Colors.crimson,
    fontWeight: '500',
  },
  errorActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
  },
  emptyCard: {
    alignItems: 'center',
    paddingVertical: Spacing.xl,
    paddingHorizontal: Spacing.lg,
  },
  emptyIconCircle: {
    width: 46,
    height: 46,
    borderRadius: Radii.pill,
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: Spacing.sm,
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: Colors.inkPrimary,
    textAlign: 'center',
  },
  emptySubtitle: {
    fontSize: 13,
    lineHeight: 19,
    color: Colors.inkSecondary,
    textAlign: 'center',
    marginTop: 4,
  },
  meterWrap: {
    gap: 4,
  },
  meterLabelRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  meterLabel: {
    fontSize: 11,
    color: Colors.inkMuted,
    fontWeight: '500',
  },
  meterPct: {
    fontSize: 11,
    fontWeight: '700',
    fontVariant: ['tabular-nums'],
  },
  meterTrack: {
    height: 5,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surfaceMuted,
    overflow: 'hidden',
  },
  meterFill: {
    height: '100%',
    borderRadius: Radii.pill,
  },
  sheetBackdrop: {
    flex: 1,
    backgroundColor: Colors.scrim,
    justifyContent: 'flex-end',
  },
  sheetContainer: {
    backgroundColor: Colors.surface,
    borderTopLeftRadius: Radii.lg,
    borderTopRightRadius: Radii.lg,
    borderTopWidth: 1,
    borderColor: Colors.borderHairline,
    paddingHorizontal: Spacing.base,
    paddingTop: Spacing.sm,
    maxHeight: '86%',
  },
  sheetHandle: {
    width: 40,
    height: 4,
    borderRadius: Radii.pill,
    backgroundColor: Colors.borderStrong,
    alignSelf: 'center',
    marginBottom: Spacing.sm,
  },
  sheetHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    paddingBottom: Spacing.md,
    borderBottomWidth: 1,
    borderBottomColor: Colors.borderHairline,
    marginBottom: Spacing.md,
  },
  sheetTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: Colors.inkPrimary,
    marginTop: 2,
  },
  sheetCloseBtn: {
    width: 34,
    height: 34,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sheetScroll: {
    flexGrow: 0,
  },
});
