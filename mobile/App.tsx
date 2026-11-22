import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  BackHandler,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import {
  clearStoredSession,
  loadStoredSession,
  saveStoredSession,
  type StoredSession,
} from './src/lib/api';
import { ensureNotificationChannelAsync } from './src/lib/notifications';
import type { AppTab, TaxProfileOut, TaxYear } from './src/lib/types';
import { Colors } from './src/theme/tokens';
import { TopBar } from './src/components/TopBar';
import { BottomDock } from './src/components/BottomDock';
import { AccountSheet } from './src/components/AccountSheet';
import { AuthScreen } from './src/screens/AuthScreen';
import { StatusScreen } from './src/screens/StatusScreen';
import { QueueScreen } from './src/screens/QueueScreen';
import { ScannerScreen } from './src/screens/ScannerScreen';
import { AlertsScreen } from './src/screens/AlertsScreen';
import { CopilotScreen } from './src/screens/CopilotScreen';

const TAB_TITLES: Record<AppTab, string> = {
  status: 'Tax Status',
  queue: 'TX Queue',
  scan: 'OCR Scanner',
  alerts: 'Compliance',
  copilot: 'Tax Copilot',
};

function TaxPilotShell() {
  const [booting, setBooting] = useState(true);
  const [session, setSession] = useState<StoredSession | null>(null);
  const [taxYear, setTaxYear] = useState<TaxYear>(2027);
  const [activeTab, setActiveTab] = useState<AppTab>('status');
  const [profile, setProfile] = useState<TaxProfileOut | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);

  const [refreshTrigger, setRefreshTrigger] = useState(0);
  const [queueBadge, setQueueBadge] = useState(0);
  const [alertsBadge, setAlertsBadge] = useState(0);

  useEffect(() => {
    void ensureNotificationChannelAsync().catch(() => undefined);
    void loadStoredSession()
      .then((stored) => {
        setSession(stored);
      })
      .finally(() => {
        setBooting(false);
      });
  }, []);

  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (accountOpen) {
        setAccountOpen(false);
        return true;
      }
      if (session && activeTab !== 'status') {
        setActiveTab('status');
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [accountOpen, session, activeTab]);

  const handleSessionUpdate = useCallback((next: StoredSession | null) => {
    setSession(next);
    if (!next) {
      setProfile(null);
      setQueueBadge(0);
      setAlertsBadge(0);
    } else {
      void saveStoredSession(next).catch(() => undefined);
      setRefreshTrigger((n) => n + 1);
    }
  }, []);

  const handleSignOut = useCallback(async () => {
    setAccountOpen(false);
    await clearStoredSession();
    setSession(null);
    setProfile(null);
    setQueueBadge(0);
    setAlertsBadge(0);
    setActiveTab('status');
  }, []);

  const handleDataMutated = useCallback(() => {
    setRefreshTrigger((n) => n + 1);
  }, []);

  if (booting) {
    return (
      <View style={styles.bootWrap}>
        <ActivityIndicator size="large" color={Colors.emerald} />
        <Text style={styles.bootText}>Unlocking encrypted session...</Text>
        <StatusBar style="dark" />
      </View>
    );
  }

  if (!session) {
    return (
      <View style={styles.root}>
        <StatusBar style="dark" />
        <AuthScreen
          onAuthenticated={(next) => {
            setSession(next);
            setActiveTab('status');
            setRefreshTrigger((n) => n + 1);
          }}
        />
      </View>
    );
  }

  return (
    <View style={styles.root}>
      <StatusBar style="dark" />
      <TopBar
        title={TAB_TITLES[activeTab]}
        subtitle={`${session.user.full_name} · Switch / Settings`}
        userName={session.user.full_name}
        taxYear={taxYear}
        onChangeTaxYear={setTaxYear}
        onOpenAccount={() => setAccountOpen(true)}
      />

      <View style={styles.stage}>
        {activeTab === 'status' ? (
          <StatusScreen
            session={session}
            taxYear={taxYear}
            refreshTrigger={refreshTrigger}
            onSessionUpdate={handleSessionUpdate}
            onProfileLoaded={setProfile}
            onNavigateTab={setActiveTab}
          />
        ) : null}

        {activeTab === 'queue' ? (
          <QueueScreen
            session={session}
            taxYear={taxYear}
            refreshTrigger={refreshTrigger}
            onSessionUpdate={handleSessionUpdate}
            onDataMutated={handleDataMutated}
            onSummaryCount={setQueueBadge}
          />
        ) : null}

        {activeTab === 'scan' ? (
          <ScannerScreen
            session={session}
            taxYear={taxYear}
            refreshTrigger={refreshTrigger}
            onSessionUpdate={handleSessionUpdate}
            onDataMutated={handleDataMutated}
            onNavigateTab={setActiveTab}
          />
        ) : null}

        {activeTab === 'alerts' ? (
          <AlertsScreen
            session={session}
            taxYear={taxYear}
            refreshTrigger={refreshTrigger}
            onSessionUpdate={handleSessionUpdate}
            onUrgentCount={setAlertsBadge}
          />
        ) : null}

        {activeTab === 'copilot' ? (
          <CopilotScreen
            session={session}
            taxYear={taxYear}
            onSessionUpdate={handleSessionUpdate}
          />
        ) : null}
      </View>

      <BottomDock
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        queueBadgeCount={queueBadge}
        alertsBadgeCount={alertsBadge}
      />

      <AccountSheet
        visible={accountOpen}
        onClose={() => setAccountOpen(false)}
        session={session}
        profile={profile}
        onSessionUpdate={handleSessionUpdate}
        onSignOut={handleSignOut}
      />
    </View>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <TaxPilotShell />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    backgroundColor: Colors.canvas,
  },
  stage: {
    flex: 1,
  },
  bootWrap: {
    flex: 1,
    backgroundColor: Colors.canvas,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
  },
  bootText: {
    fontSize: 13,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
});
