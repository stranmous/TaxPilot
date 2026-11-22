export const Colors = {
  canvas: '#F8F7F4',
  surface: '#FFFFFF',
  surfaceSubtle: '#F2F0EA',
  surfaceMuted: '#EAE7DF',
  borderHairline: '#E6E4DD',
  borderStrong: '#D1CFC7',
  inkPrimary: '#111827',
  inkSecondary: '#4B5563',
  inkMuted: '#6B7280',
  emerald: '#0B5D45',
  emeraldDark: '#094A37',
  emeraldSoft: '#ECFDF5',
  emeraldBorder: '#A7F3D0',
  amber: '#92400E',
  amberSoft: '#FFFBEB',
  amberBorder: '#FDE68A',
  crimson: '#991B1B',
  crimsonSoft: '#FEF2F2',
  crimsonBorder: '#FECACA',
  slate: '#1E293B',
  slateSoft: '#F1F5F9',
  slateBorder: '#CBD5E1',
  white: '#FFFFFF',
  scrim: 'rgba(17, 24, 39, 0.45)',
} as const;

export const Spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  base: 16,
  lg: 20,
  xl: 24,
} as const;

export const Radii = {
  sm: 8,
  md: 12,
  lg: 16,
  pill: 999,
} as const;

export const Typography = {
  tabular: {
    fontVariant: ['tabular-nums' as const],
  },
  eyebrow: {
    fontSize: 11,
    fontWeight: '700' as const,
    letterSpacing: 1.1,
    textTransform: 'uppercase' as const,
    color: Colors.inkMuted,
  },
  title: {
    fontSize: 22,
    fontWeight: '700' as const,
    letterSpacing: -0.3,
    color: Colors.inkPrimary,
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '700' as const,
    letterSpacing: -0.15,
    color: Colors.inkPrimary,
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    color: Colors.inkSecondary,
  },
  caption: {
    fontSize: 12,
    lineHeight: 16,
    color: Colors.inkMuted,
  },
  metricHero: {
    fontSize: 28,
    fontWeight: '700' as const,
    letterSpacing: -0.6,
    fontVariant: ['tabular-nums' as const],
    color: Colors.inkPrimary,
  },
  metricMd: {
    fontSize: 18,
    fontWeight: '700' as const,
    letterSpacing: -0.3,
    fontVariant: ['tabular-nums' as const],
    color: Colors.inkPrimary,
  },
} as const;
