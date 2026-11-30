import { useCallback, useEffect, useRef, useState, type ComponentRef } from 'react';
import {
  ActivityIndicator,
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
import { apiFetch, type StoredSession } from '../lib/api';
import { hapticSuccess, hapticTick, hapticWarning } from '../lib/haptics';
import type {
  CitationOut,
  CopilotAskResponse,
  CopilotMessageOut,
  CopilotSessionOut,
  TaxYear,
} from '../lib/types';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import {
  Badge,
  Card,
  ErrorBanner,
  SheetModal,
} from '../components/UIPrimitives';

interface CopilotScreenProps {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

const STARTER_PROMPTS = [
  'What is the PSEB IT export final tax rate u/s 154A vs non-PSEB?',
  'When does Sec 147 quarterly advance tax apply to individuals?',
  'Why is SBP purpose code 9471 disqualified from Sec 154A IT exports?',
  'Explain Sec 63 VPS retirement tax credit limits for freelancers.',
];

function renderInlineParts(
  text: string,
  italic = false,
): React.ReactNode[] {
  const parts = text.split(
    /(\*\*(?:[^*]|\*(?!\*))+\*\*|\*(?:[^*]|\*\*[^*]+\*\*)+\*|`[^`]+`)/g,
  );
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <Text
          key={idx}
          style={[styles.msgBold, italic && styles.msgItalic]}
        >
          {renderInlineParts(part.slice(2, -2), italic)}
        </Text>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <Text key={idx} style={styles.msgItalic}>
          {renderInlineParts(part.slice(1, -1), true)}
        </Text>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <Text key={idx} style={[styles.msgCode, italic && styles.msgItalic]}>
          {part.slice(1, -1)}
        </Text>
      );
    }
    return part;
  });
}

function FormattedMessageText({ content }: { content: string }) {
  const normalized = content.replace(/^[-*]\s+/gm, '• ');
  return <Text style={styles.msgBody}>{renderInlineParts(normalized)}</Text>;
}

export function CopilotScreen({
  session,
  taxYear,
  onSessionUpdate,
}: CopilotScreenProps) {
  const [sessions, setSessions] = useState<CopilotSessionOut[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<CopilotMessageOut[]>([]);
  const [question, setQuestion] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeCitation, setActiveCitation] = useState<CitationOut | null>(null);
  const scrollRef = useRef<ComponentRef<typeof ScrollView> | null>(null);

  const loadSessions = useCallback(
    async (signal?: AbortSignal) => {
      setLoadingSessions(true);
      try {
        const list = await apiFetch<CopilotSessionOut[]>('/copilot/sessions', {
          session,
          onSessionUpdate,
          signal,
        });
        setSessions(list);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load conversations.');
      } finally {
        setLoadingSessions(false);
      }
    },
    [session, onSessionUpdate],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSessions(controller.signal);
    return () => controller.abort();
  }, [loadSessions]);

  const handleSelectSession = async (sessionId: string) => {
    void hapticTick();
    setActiveSessionId(sessionId);
    setError(null);
    try {
      const msgs = await apiFetch<CopilotMessageOut[]>(
        `/copilot/sessions/${sessionId}/messages`,
        { session, onSessionUpdate },
      );
      setMessages(msgs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load conversation history.');
    }
  };

  const handleNewChat = () => {
    void hapticTick();
    setActiveSessionId(null);
    setMessages([]);
    setError(null);
  };

  const handleSend = async (promptText?: string) => {
    const q = (promptText ?? question).trim();
    if (q.length < 3 || sending) return;

    setSending(true);
    setError(null);
    if (!promptText) setQuestion('');

    try {
      const resp = await apiFetch<CopilotAskResponse>('/copilot/ask', {
        method: 'POST',
        session,
        onSessionUpdate,
        timeoutMs: 45000,
        body: {
          question: q,
          tax_year: taxYear,
          session_id: activeSessionId,
        },
      });
      await hapticSuccess();
      setActiveSessionId(resp.session_id);

      const nowIso = new Date().toISOString();
      setMessages((prev) => [
        ...prev,
        {
          id: `u_${Date.now()}`,
          role: 'USER',
          content: resp.redacted_question,
          citations: [],
          pii_redactions_count: resp.pii_redactions_count,
          created_at: nowIso,
        },
        {
          id: `a_${Date.now()}`,
          role: 'ASSISTANT',
          content: resp.answer,
          citations: resp.citations,
          pii_redactions_count: resp.pii_redactions_count,
          created_at: nowIso,
        },
      ]);
      void loadSessions();
      setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 120);
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Assistant request failed.');
    } finally {
      setSending(false);
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <View style={styles.shieldBar}>
        <Feather name="shield" size={14} color={Colors.emerald} />
        <Text style={styles.shieldText} numberOfLines={2}>
          Your personal details (CNIC, IBAN, phone) are kept private.
        </Text>
      </View>

      <View style={styles.sessionBar}>
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.sessionScroll}
        >
          <Pressable
            onPress={handleNewChat}
            style={[styles.sessChip, activeSessionId === null && styles.sessChipActive]}
          >
            <Feather
              name="plus"
              size={13}
              color={activeSessionId === null ? Colors.white : Colors.emerald}
            />
            <Text
              style={[
                styles.sessText,
                activeSessionId === null && { color: Colors.white },
              ]}
            >
              New Chat
            </Text>
          </Pressable>

          {loadingSessions && sessions.length === 0 ? (
            <ActivityIndicator size="small" color={Colors.emerald} style={{ marginLeft: 8 }} />
          ) : (
            sessions.slice(0, 10).map((s) => {
              const active = s.id === activeSessionId;
              return (
                <Pressable
                  key={s.id}
                  onPress={() => void handleSelectSession(s.id)}
                  style={[styles.sessChip, active && styles.sessChipActive]}
                >
                  <Text
                    style={[styles.sessText, active && { color: Colors.white }]}
                    numberOfLines={1}
                  >
                    {s.title}
                  </Text>
                </Pressable>
              );
            })
          )}
        </ScrollView>
      </View>

      <ScrollView
        ref={scrollRef}
        style={styles.feed}
        contentContainerStyle={styles.feedContent}
        keyboardShouldPersistTaps="handled"
      >
        {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}

        {messages.length === 0 ? (
          <View style={{ gap: Spacing.md }}>
            <Card style={{ gap: Spacing.sm }}>
              <Text style={Typography.eyebrow}>Tax Assistant</Text>
              <Text style={Typography.sectionTitle}>
                Pakistan Income Tax &amp; FBR Rules
              </Text>
              <Text style={styles.introSub}>
                Get answers grounded in Pakistan tax law with section citations.
              </Text>
            </Card>

            <View style={{ gap: Spacing.sm }}>
              <Text style={Typography.eyebrow}>Suggested Questions</Text>
              {STARTER_PROMPTS.map((prompt) => (
                <Pressable
                  key={prompt}
                  onPress={() => void handleSend(prompt)}
                  style={({ pressed }) => [styles.starterChip, pressed && { opacity: 0.78 }]}
                >
                  <Text style={styles.starterText}>{prompt}</Text>
                  <Feather name="arrow-up-right" size={15} color={Colors.emerald} />
                </Pressable>
              ))}
            </View>
          </View>
        ) : (
          messages.map((m) => {
            const isUser = m.role === 'USER';
            return (
              <View
                key={m.id}
                style={[
                  styles.msgCard,
                  isUser ? styles.msgUser : styles.msgAssistant,
                ]}
              >
                <View style={styles.msgHeader}>
                  <Text style={[styles.msgRole, isUser && { color: Colors.emeraldDark }]}>
                    {isUser ? 'You' : 'Tax Assistant'}
                  </Text>
                  {m.pii_redactions_count > 0 ? (
                    <Badge
                      label="Privacy Protected"
                      tone="amber"
                      icon="shield"
                    />
                  ) : null}
                </View>

                <FormattedMessageText content={m.content} />

                {!isUser && m.citations.length > 0 ? (
                  <View style={styles.citationWrap}>
                    {m.citations.map((c) => (
                      <Pressable
                        key={`${m.id}_${c.chunk_id}`}
                        onPress={() => {
                          void hapticTick();
                          setActiveCitation(c);
                        }}
                        style={({ pressed }) => [styles.citChip, pressed && { opacity: 0.75 }]}
                      >
                        <Feather name="book-open" size={11} color={Colors.emerald} />
                        <Text style={styles.citText}>{c.citation_tag}</Text>
                      </Pressable>
                    ))}
                  </View>
                ) : null}
              </View>
            );
          })
        )}
      </ScrollView>

      <View style={styles.composerBar}>
        <TextInput
          value={question}
          onChangeText={setQuestion}
          placeholder={`Ask a TY${taxYear} Pakistan tax question...`}
          placeholderTextColor={Colors.inkMuted}
          multiline
          maxLength={800}
          style={styles.composerInput}
        />
        <Pressable
          onPress={() => void handleSend()}
          disabled={sending || question.trim().length < 3}
          accessibilityLabel="Send question"
          style={({ pressed }) => [
            styles.sendBtn,
            (sending || question.trim().length < 3) && { opacity: 0.45 },
            pressed && { opacity: 0.85 },
          ]}
        >
          {sending ? (
            <ActivityIndicator size="small" color={Colors.white} />
          ) : (
            <Feather name="send" size={17} color={Colors.white} />
          )}
        </Pressable>
      </View>

      <SheetModal
        visible={activeCitation !== null}
        onClose={() => setActiveCitation(null)}
        eyebrow={activeCitation?.source_doc ?? 'Statutory Source'}
        title={
          activeCitation
            ? `${activeCitation.citation_tag} · ${activeCitation.title}`
            : 'Statutory Citation'
        }
      >
        {activeCitation ? (
          <View style={{ gap: Spacing.md }}>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
              <Badge label={`Section ${activeCitation.section_number}`} tone="emerald" />
            </View>
            <View style={styles.excerptBox}>
              <Text style={styles.excerptText}>{activeCitation.excerpt}</Text>
            </View>
          </View>
        ) : null}
      </SheetModal>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: Colors.canvas,
  },
  shieldBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: Colors.emeraldSoft,
    borderBottomWidth: 1,
    borderBottomColor: Colors.emeraldBorder,
    paddingHorizontal: Spacing.base,
    paddingVertical: 8,
  },
  shieldText: {
    flex: 1,
    fontSize: 11,
    fontWeight: '600',
    color: Colors.emeraldDark,
  },
  sessionBar: {
    backgroundColor: Colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: Colors.borderHairline,
    paddingVertical: 8,
  },
  sessionScroll: {
    paddingHorizontal: Spacing.base,
    gap: Spacing.xs,
    alignItems: 'center',
  },
  sessChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    maxWidth: 170,
    paddingHorizontal: 11,
    paddingVertical: 6,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
  },
  sessChipActive: {
    backgroundColor: Colors.emerald,
    borderColor: Colors.emerald,
  },
  sessText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
  },
  feed: {
    flex: 1,
  },
  feedContent: {
    padding: Spacing.base,
    gap: Spacing.md,
    paddingBottom: Spacing.lg,
  },
  introSub: {
    fontSize: 13,
    lineHeight: 19,
    color: Colors.inkSecondary,
  },
  starterChip: {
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
  starterText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    fontWeight: '600',
    color: Colors.inkPrimary,
  },
  msgCard: {
    borderRadius: Radii.md,
    borderWidth: 1,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  msgUser: {
    backgroundColor: Colors.emeraldSoft,
    borderColor: Colors.emeraldBorder,
    marginLeft: 24,
  },
  msgAssistant: {
    backgroundColor: Colors.surface,
    borderColor: Colors.borderHairline,
    marginRight: 16,
  },
  msgHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    flexWrap: 'wrap',
    gap: 6,
  },
  msgRole: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.7,
    textTransform: 'uppercase',
    color: Colors.inkMuted,
  },
  msgBody: {
    fontSize: 14,
    lineHeight: 21,
    color: Colors.inkPrimary,
  },
  msgBold: {
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  msgItalic: {
    fontStyle: 'italic',
  },
  msgCode: {
    fontFamily: Platform.OS === 'android' ? 'monospace' : 'Menlo',
    fontSize: 12.5,
    backgroundColor: Colors.surfaceSubtle,
    color: Colors.emeraldDark,
  },
  citationWrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
    marginTop: 2,
  },
  citChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
    borderRadius: Radii.pill,
    paddingHorizontal: 9,
    paddingVertical: 4,
  },
  citText: {
    fontSize: 11,
    fontWeight: '700',
    color: Colors.emerald,
  },
  metaFoot: {
    gap: 2,
    paddingHorizontal: 4,
  },
  metaText: {
    fontSize: 11,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  metaDisclaimer: {
    fontSize: 11,
    lineHeight: 15,
    color: Colors.inkMuted,
  },
  composerBar: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: Spacing.sm,
    backgroundColor: Colors.surface,
    borderTopWidth: 1,
    borderTopColor: Colors.borderHairline,
    paddingHorizontal: Spacing.base,
    paddingVertical: Spacing.sm,
  },
  composerInput: {
    flex: 1,
    minHeight: 42,
    maxHeight: 100,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderStrong,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: 9,
    fontSize: 14,
    color: Colors.inkPrimary,
  },
  sendBtn: {
    width: 42,
    height: 42,
    borderRadius: Radii.md,
    backgroundColor: Colors.emerald,
    alignItems: 'center',
    justifyContent: 'center',
  },
  excerptBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.md,
    padding: Spacing.md,
  },
  excerptText: {
    fontSize: 13,
    lineHeight: 20,
    color: Colors.inkPrimary,
  },
});
