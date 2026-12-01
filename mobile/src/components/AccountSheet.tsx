import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { Feather } from '@expo/vector-icons';
import {
  DEFAULT_API_BASE_URL,
  apiFetch,
  getApiBaseUrl,
  isOfflineSession,
  pingBackendHealth,
  saveStoredSession,
  setApiBaseUrl,
  tokenResponseToSession,
  type StoredSession,
} from '../lib/api';
import { DEMO_PERSONAS, SEGMENT_LABELS } from '../lib/format';
import { hapticSuccess, hapticWarning } from '../lib/haptics';
import type { TaxProfileOut, TokenResponse } from '../lib/types';
import { Colors, Radii, Spacing } from '../theme/tokens';
import { Badge, Button, Card, SheetModal } from './UIPrimitives';

interface AccountSheetProps {
  visible: boolean;
  onClose: () => void;
  session: StoredSession;
  profile: TaxProfileOut | null;
  onSessionUpdate: (s: StoredSession | null) => void;
  onSignOut: () => Promise<void>;
}

export function AccountSheet({
  visible,
  onClose,
  session,
  profile,
  onSessionUpdate,
  onSignOut,
}: AccountSheetProps) {
  const [endpointDraft, setEndpointDraft] = useState(DEFAULT_API_BASE_URL);
  const [pingResult, setPingResult] = useState<{ ok: boolean; detail: string } | null>(null);
  const [switchingEmail, setSwitchingEmail] = useState<string | null>(null);
  const [switchError, setSwitchError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (!visible) return;
    setPingResult(null);
    setSwitchError(null);
    void getApiBaseUrl().then(setEndpointDraft);
  }, [visible]);

  const handleSwitchPersona = async (email: string, password: string) => {
    setSwitchingEmail(email);
    setSwitchError(null);
    try {
      const res = await apiFetch<TokenResponse>('/auth/login', {
        method: 'POST',
        offlineOnly: isOfflineSession(session) && !pingResult?.ok,
        body: { email, password },
      });
      const next = tokenResponseToSession(res);
      await saveStoredSession(next);
      await hapticSuccess();
      onSessionUpdate(next);
      onClose();
    } catch (err) {
      await hapticWarning();
      setSwitchError(err instanceof Error ? err.message : 'Unable to switch persona.');
    } finally {
      setSwitchingEmail(null);
    }
  };

  const handleSaveAndTestEndpoint = async () => {
    setTesting(true);
    try {
      const normalized = await setApiBaseUrl(endpointDraft);
      setEndpointDraft(normalized);
      const res = await pingBackendHealth(normalized);
      setPingResult({ ok: res.ok, detail: res.detail });
    } finally {
      setTesting(false);
    }
  };

  const handleResetEndpoint = async () => {
    setTesting(true);
    try {
      const def = await setApiBaseUrl(null);
      setEndpointDraft(def);
      const res = await pingBackendHealth(def);
      setPingResult({ ok: res.ok, detail: res.detail });
    } finally {
      setTesting(false);
    }
  };

  return (
    <SheetModal
      visible={visible}
      onClose={onClose}
      eyebrow="Account"
      title={session.user.full_name}
    >
      <View style={{ gap: Spacing.md }}>
        <Card style={{ backgroundColor: Colors.surfaceSubtle }}>
          <View style={styles.identityRow}>
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={styles.emailText}>{session.user.email}</Text>
              <Text style={styles.segmentText}>
                {profile ? SEGMENT_LABELS[profile.taxpayer_segment] : 'Taxpayer Profile'}
              </Text>
            </View>
            <Badge
              label={isOfflineSession(session) ? 'Offline Mode' : 'Live Server'}
              tone={isOfflineSession(session) ? 'amber' : 'emerald'}
              icon={isOfflineSession(session) ? 'smartphone' : 'wifi'}
            />
          </View>
          {profile ? (
            <View style={styles.chipRow}>
              <Badge
                label={profile.is_atl_filer ? 'ATL Active Filer' : 'Non-ATL (10th Sch.)'}
                tone={profile.is_atl_filer ? 'emerald' : 'crimson'}
              />
              <Badge
                label={profile.is_pseb_registered ? 'PSEB 0.25% FTR' : 'PSEB Unregistered'}
                tone={profile.is_pseb_registered ? 'emerald' : 'neutral'}
              />
            </View>
          ) : null}
        </Card>

        <View style={{ gap: Spacing.sm }}>
          <Text style={styles.groupHeading}>Switch Account</Text>
          {switchError ? (
            <Text style={styles.errInline}>{switchError}</Text>
          ) : null}
          {DEMO_PERSONAS.map((p) => {
            const isCurrent = p.email.toLowerCase() === session.user.email.toLowerCase();
            const isBusy = switchingEmail === p.email;
            return (
              <Pressable
                key={p.key}
                disabled={isCurrent || switchingEmail !== null}
                onPress={() => void handleSwitchPersona(p.email, p.password)}
                style={({ pressed }) => [
                  styles.personaRow,
                  isCurrent && styles.personaRowActive,
                  pressed && !isCurrent && { opacity: 0.78 },
                ]}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={styles.personaTitleRow}>
                    <Text style={styles.personaName}>{p.name}</Text>
                    <Badge label={p.badge} tone={isCurrent ? 'emerald' : 'neutral'} />
                  </View>
                  <Text style={styles.personaSummary}>{p.summary}</Text>
                </View>
                <Feather
                  name={isCurrent ? 'check-circle' : isBusy ? 'loader' : 'arrow-right'}
                  size={16}
                  color={isCurrent ? Colors.emerald : Colors.inkMuted}
                />
              </Pressable>
            );
          })}
        </View>

        <View style={{ gap: Spacing.sm }}>
          <Text style={styles.groupHeading}>Server Connection</Text>
          <TextInput
            value={endpointDraft}
            onChangeText={setEndpointDraft}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder={DEFAULT_API_BASE_URL}
            placeholderTextColor={Colors.inkMuted}
            style={styles.input}
          />
          <View style={styles.btnRow}>
            <Button
              label="Save & Test"
              icon="wifi"
              compact
              loading={testing}
              onPress={() => void handleSaveAndTestEndpoint()}
              style={{ flex: 1 }}
            />
            <Button
              label="Reset Default"
              variant="secondary"
              compact
              disabled={testing}
              onPress={() => void handleResetEndpoint()}
            />
          </View>
          {pingResult ? (
            <View
              style={[
                styles.pingBox,
                {
                  backgroundColor: pingResult.ok ? Colors.emeraldSoft : Colors.crimsonSoft,
                  borderColor: pingResult.ok ? Colors.emeraldBorder : Colors.crimsonBorder,
                },
              ]}
            >
              <Text
                style={{
                  fontSize: 12,
                  fontWeight: '600',
                  color: pingResult.ok ? Colors.emerald : Colors.crimson,
                }}
              >
                {pingResult.detail}
              </Text>
            </View>
          ) : null}
        </View>

        <Button
          label="Sign Out"
          icon="log-out"
          variant="danger"
          onPress={() => void onSignOut()}
        />
      </View>
    </SheetModal>
  );
}

const styles = StyleSheet.create({
  identityRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  emailText: {
    fontSize: 14,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  segmentText: {
    fontSize: 12,
    color: Colors.inkSecondary,
  },
  chipRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.xs,
    marginTop: Spacing.sm,
  },
  groupHeading: {
    fontSize: 12,
    fontWeight: '700',
    letterSpacing: 0.8,
    textTransform: 'uppercase',
    color: Colors.inkMuted,
  },
  errInline: {
    fontSize: 12,
    color: Colors.crimson,
    fontWeight: '600',
  },
  personaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.md,
    padding: Spacing.md,
  },
  personaRowActive: {
    backgroundColor: Colors.emeraldSoft,
    borderColor: Colors.emeraldBorder,
  },
  personaTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    flexWrap: 'wrap',
    gap: 6,
  },
  personaName: {
    fontSize: 14,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  personaSummary: {
    fontSize: 12,
    lineHeight: 16,
    color: Colors.inkSecondary,
  },
  input: {
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderStrong,
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.md,
    paddingVertical: 10,
    fontSize: 13,
    color: Colors.inkPrimary,
  },
  btnRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  pingBox: {
    borderWidth: 1,
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
  },
});
