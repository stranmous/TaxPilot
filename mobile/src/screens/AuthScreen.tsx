import { useEffect, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { Feather } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  DEFAULT_API_BASE_URL,
  apiFetch,
  getApiBaseUrl,
  pingBackendHealth,
  saveStoredSession,
  setApiBaseUrl,
  tokenResponseToSession,
  type StoredSession,
} from '../lib/api';
import { DEMO_PERSONAS, SEGMENT_LABELS } from '../lib/format';
import { hapticSuccess, hapticTick, hapticWarning } from '../lib/haptics';
import type { TaxpayerSegment, TokenResponse } from '../lib/types';
import { Colors, Radii, Spacing } from '../theme/tokens';
import { Badge, Button, Card, ErrorBanner } from '../components/UIPrimitives';

interface AuthScreenProps {
  onAuthenticated: (session: StoredSession) => void;
}

const SEGMENTS: TaxpayerSegment[] = [
  'FREELANCER_IT',
  'SALARIED',
  'SOLO_BUSINESS_MIXED',
  'CREATOR',
];

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const insets = useSafeAreaInsets();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState('');
  const [segment, setSegment] = useState<TaxpayerSegment>('FREELANCER_IT');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showEndpoint, setShowEndpoint] = useState(false);
  const [apiUrl, setApiUrl] = useState(DEFAULT_API_BASE_URL);
  const [pingNote, setPingNote] = useState<string | null>(null);
  const [offlineOnly, setOfflineOnly] = useState(false);

  useEffect(() => {
    void getApiBaseUrl().then(setApiUrl);
  }, []);

  const submitCredentials = async (
    targetEmail: string,
    targetPassword: string,
    isRegister = false,
  ) => {
    const cleanEmail = targetEmail.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setError('Enter a valid taxpayer email address.');
      return;
    }
    if (targetPassword.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }
    if (isRegister && fullName.trim().length < 2) {
      setError('Enter your full legal name.');
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const res = isRegister
        ? await apiFetch<TokenResponse>('/auth/register', {
            method: 'POST',
            offlineOnly,
            body: {
              email: cleanEmail,
              password: targetPassword,
              full_name: fullName.trim(),
              taxpayer_segment: segment,
            },
          })
        : await apiFetch<TokenResponse>('/auth/login', {
            method: 'POST',
            offlineOnly,
            body: {
              email: cleanEmail,
              password: targetPassword,
            },
          });

      const session = tokenResponseToSession(res);
      await saveStoredSession(session);
      await hapticSuccess();
      onAuthenticated(session);
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleTestEndpoint = async () => {
    const norm = await setApiBaseUrl(apiUrl);
    setApiUrl(norm);
    const res = await pingBackendHealth(norm);
    if (res.ok) {
      setOfflineOnly(false);
      setPingNote(`Connected: ${res.baseUrl}`);
    } else {
      setPingNote('No server detected — Demo Accounts & Sign Up work offline.');
    }
  };

  return (
    <KeyboardAvoidingView
      style={{ flex: 1, backgroundColor: Colors.canvas }}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView
        contentContainerStyle={[
          styles.scrollContent,
          {
            paddingTop: Math.max(insets.top, Spacing.lg) + 12,
            paddingBottom: Math.max(insets.bottom, Spacing.xl) + 12,
          },
        ]}
        keyboardShouldPersistTaps="handled"
      >
        <View style={styles.masthead}>
          <View style={styles.brandRow}>
            <View style={styles.logoMark}>
              <Text style={styles.logoMarkText}>TP</Text>
            </View>
            <View>
              <Text style={styles.mastheadEyebrow}>PAKISTAN FBR · TY2026 &amp; TY2027</Text>
              <Text style={styles.mastheadTitle}>TaxPilot Companion</Text>
            </View>
          </View>
          <Text style={styles.mastheadSub}>
            Sign in to track your taxes, receipts, and FBR deadlines.
          </Text>
        </View>

        <Card style={{ gap: Spacing.md }}>
          <View style={styles.modeSwitch}>
            {(['login', 'register'] as const).map((m) => {
              const active = mode === m;
              return (
                <Pressable
                  key={m}
                  onPress={() => {
                    void hapticTick();
                    setMode(m);
                    setError(null);
                  }}
                  style={[styles.modeTab, active && styles.modeTabActive]}
                >
                  <Text style={[styles.modeTabText, active && styles.modeTabTextActive]}>
                    {m === 'login' ? 'Sign In' : 'Create Account'}
                  </Text>
                </Pressable>
              );
            })}
          </View>

          {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}

          {mode === 'register' ? (
            <View style={styles.fieldGroup}>
              <Text style={styles.label}>Full Legal Name</Text>
              <TextInput
                value={fullName}
                onChangeText={setFullName}
                placeholder="e.g. Hamza Tariq"
                placeholderTextColor={Colors.inkMuted}
                style={styles.input}
                autoCapitalize="words"
              />
            </View>
          ) : null}

          <View style={styles.fieldGroup}>
            <Text style={styles.label}>Email Address</Text>
            <TextInput
              value={email}
              onChangeText={setEmail}
              placeholder="name@taxpilot.pk"
              placeholderTextColor={Colors.inkMuted}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="email-address"
              style={styles.input}
            />
          </View>

          <View style={styles.fieldGroup}>
            <Text style={styles.label}>Password</Text>
            <View style={styles.passwordWrap}>
              <TextInput
                value={password}
                onChangeText={setPassword}
                placeholder="Minimum 8 characters"
                placeholderTextColor={Colors.inkMuted}
                secureTextEntry={!showPassword}
                autoCapitalize="none"
                style={[styles.input, { flex: 1, borderWidth: 0, backgroundColor: 'transparent' }]}
              />
              <Pressable
                onPress={() => setShowPassword((s) => !s)}
                style={styles.eyeBtn}
                accessibilityLabel={showPassword ? 'Hide password' : 'Show password'}
              >
                <Feather name={showPassword ? 'eye-off' : 'eye'} size={17} color={Colors.inkMuted} />
              </Pressable>
            </View>
          </View>

          {mode === 'register' ? (
            <View style={styles.fieldGroup}>
              <Text style={styles.label}>Taxpayer Segment</Text>
              <View style={styles.segmentWrap}>
                {SEGMENTS.map((seg) => {
                  const selected = seg === segment;
                  return (
                    <Pressable
                      key={seg}
                      onPress={() => {
                        void hapticTick();
                        setSegment(seg);
                      }}
                      style={[styles.segmentChip, selected && styles.segmentChipActive]}
                    >
                      <Text style={[styles.segmentChipText, selected && styles.segmentChipTextActive]}>
                        {SEGMENT_LABELS[seg]}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>
          ) : null}

          <Button
            label={mode === 'login' ? 'Sign In' : 'Create Account'}
            icon={mode === 'login' ? 'log-in' : 'user-plus'}
            loading={loading}
            onPress={() => void submitCredentials(email, password, mode === 'register')}
          />
        </Card>

        <View style={{ gap: Spacing.sm }}>
          <View style={styles.demoHeader}>
            <Text style={styles.demoEyebrow}>DEMO ACCOUNTS</Text>
            <Pressable
              onPress={() => {
                void hapticTick();
                setOfflineOnly((v) => !v);
              }}
            >
              <Badge
                label={offlineOnly ? 'Offline Only' : 'Works Offline'}
                tone="emerald"
                icon="smartphone"
              />
            </Pressable>
          </View>
          {DEMO_PERSONAS.map((persona) => (
            <Pressable
              key={persona.key}
              disabled={loading}
              onPress={() => {
                setMode('login');
                setEmail(persona.email);
                setPassword(persona.password);
                void submitCredentials(persona.email, persona.password, false);
              }}
              style={({ pressed }) => [styles.personaCard, pressed && { opacity: 0.8 }]}
            >
              <View style={{ flex: 1, gap: 3 }}>
                <View style={styles.personaTop}>
                  <Text style={styles.personaName}>{persona.name}</Text>
                  <Badge label={persona.badge} tone="slate" />
                </View>
                <Text style={styles.personaMeta}>
                  {persona.city} · {SEGMENT_LABELS[persona.segment]}
                </Text>
                <Text style={styles.personaSummary}>{persona.summary}</Text>
              </View>
              <View style={styles.personaGo}>
                <Feather name="arrow-right" size={16} color={Colors.emerald} />
              </View>
            </Pressable>
          ))}
        </View>

        <Card style={{ gap: Spacing.sm }}>
          <Pressable
            onPress={() => setShowEndpoint((v) => !v)}
            style={styles.endpointToggle}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
              <Feather name="server" size={14} color={Colors.inkSecondary} />
              <Text style={styles.endpointTitle}>Server Address</Text>
            </View>
            <Feather
              name={showEndpoint ? 'chevron-up' : 'chevron-down'}
              size={16}
              color={Colors.inkMuted}
            />
          </Pressable>
          {showEndpoint ? (
            <View style={{ gap: Spacing.sm, marginTop: 4 }}>
              <TextInput
                value={apiUrl}
                onChangeText={setApiUrl}
                autoCapitalize="none"
                autoCorrect={false}
                placeholder={DEFAULT_API_BASE_URL}
                placeholderTextColor={Colors.inkMuted}
                style={styles.input}
              />
              <View style={{ flexDirection: 'row', gap: Spacing.sm }}>
                <Button
                  label="Test Connection"
                  icon="activity"
                  variant="secondary"
                  compact
                  onPress={() => void handleTestEndpoint()}
                  style={{ flex: 1 }}
                />
                <Button
                  label="Reset Default"
                  variant="ghost"
                  compact
                  onPress={() => {
                    void setApiBaseUrl(null).then((u) => {
                      setApiUrl(u);
                      setPingNote(`Reset to ${u}`);
                    });
                  }}
                />
              </View>
              {pingNote ? <Text style={styles.pingNote}>{pingNote}</Text> : null}
            </View>
          ) : null}
        </Card>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  scrollContent: {
    paddingHorizontal: Spacing.base,
    gap: Spacing.base,
  },
  masthead: {
    gap: Spacing.sm,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.md,
  },
  logoMark: {
    width: 44,
    height: 44,
    borderRadius: Radii.md,
    backgroundColor: Colors.emerald,
    alignItems: 'center',
    justifyContent: 'center',
  },
  logoMarkText: {
    color: Colors.white,
    fontSize: 16,
    fontWeight: '800',
    letterSpacing: 0.5,
  },
  mastheadEyebrow: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1.1,
    color: Colors.emerald,
  },
  mastheadTitle: {
    fontSize: 24,
    fontWeight: '700',
    color: Colors.inkPrimary,
    letterSpacing: -0.4,
  },
  mastheadSub: {
    fontSize: 13,
    lineHeight: 19,
    color: Colors.inkSecondary,
  },
  modeSwitch: {
    flexDirection: 'row',
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    padding: 3,
    gap: 4,
  },
  modeTab: {
    flex: 1,
    alignItems: 'center',
    paddingVertical: 8,
    borderRadius: 6,
  },
  modeTabActive: {
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
  },
  modeTabText: {
    fontSize: 13,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  modeTabTextActive: {
    color: Colors.inkPrimary,
    fontWeight: '700',
  },
  fieldGroup: {
    gap: 6,
  },
  label: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
  },
  input: {
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderStrong,
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.md,
    paddingVertical: 11,
    fontSize: 15,
    color: Colors.inkPrimary,
  },
  passwordWrap: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderStrong,
    borderRadius: Radii.sm,
  },
  eyeBtn: {
    paddingHorizontal: Spacing.md,
    paddingVertical: 11,
  },
  segmentWrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.xs,
  },
  segmentChip: {
    paddingHorizontal: 10,
    paddingVertical: 7,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    backgroundColor: Colors.surfaceSubtle,
  },
  segmentChipActive: {
    backgroundColor: Colors.emeraldSoft,
    borderColor: Colors.emerald,
  },
  segmentChipText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
  },
  segmentChipTextActive: {
    color: Colors.emerald,
    fontWeight: '700',
  },
  trustFoot: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingTop: 2,
  },
  trustFootText: {
    flex: 1,
    fontSize: 11,
    color: Colors.inkMuted,
  },
  demoHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 4,
  },
  demoEyebrow: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1.0,
    color: Colors.inkMuted,
  },
  personaCard: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.md,
    padding: Spacing.md,
  },
  personaTop: {
    flexDirection: 'row',
    alignItems: 'center',
    flexWrap: 'wrap',
    gap: 6,
  },
  personaName: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  personaMeta: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.emerald,
  },
  personaSummary: {
    fontSize: 12,
    lineHeight: 16,
    color: Colors.inkSecondary,
  },
  personaGo: {
    width: 32,
    height: 32,
    borderRadius: Radii.pill,
    backgroundColor: Colors.emeraldSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  endpointToggle: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  endpointTitle: {
    fontSize: 13,
    fontWeight: '600',
    color: Colors.inkSecondary,
  },
  endpointPreview: {
    fontSize: 12,
    color: Colors.inkMuted,
  },
  pingNote: {
    fontSize: 12,
    color: Colors.inkSecondary,
    fontWeight: '500',
  },
});
