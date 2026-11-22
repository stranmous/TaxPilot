import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Linking,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { CameraView, useCameraPermissions, type FlashMode } from 'expo-camera';
import * as DocumentPicker from 'expo-document-picker';
import { Feather } from '@expo/vector-icons';
import { apiFetch, apiUploadFile, type StoredSession } from '../lib/api';
import { DOC_TYPE_OPTIONS, formatShortDate } from '../lib/format';
import { hapticSuccess, hapticTick, hapticWarning } from '../lib/haptics';
import type { AppTab, DocumentOut, TaxYear } from '../lib/types';
import { Colors, Radii, Spacing, Typography } from '../theme/tokens';
import {
  Badge,
  Button,
  Card,
  ConfidenceMeter,
  EmptyState,
  ErrorBanner,
  SectionHeader,
} from '../components/UIPrimitives';

interface ScannerScreenProps {
  session: StoredSession;
  taxYear: TaxYear;
  refreshTrigger: number;
  onSessionUpdate: (s: StoredSession | null) => void;
  onDataMutated: () => void;
  onNavigateTab: (tab: AppTab) => void;
}

type ScannerMode = 'camera' | 'file' | 'vault';

interface StagedFile {
  uri: string;
  name: string;
  mimeType: string;
  sizeBytes?: number;
  isImage: boolean;
}

export function ScannerScreen({
  session,
  taxYear,
  refreshTrigger,
  onSessionUpdate,
  onDataMutated,
  onNavigateTab,
}: ScannerScreenProps) {
  const [mode, setMode] = useState<ScannerMode>('camera');
  const [docType, setDocType] = useState<string>('AUTO');
  const [flash, setFlash] = useState<FlashMode>('off');
  const [cameraReady, setCameraReady] = useState(false);
  const cameraRef = useRef<CameraView | null>(null);
  const [permission, requestPermission] = useCameraPermissions();

  const [stagedFile, setStagedFile] = useState<StagedFile | null>(null);
  const [uploading, setUploading] = useState(false);
  const [resultDoc, setResultDoc] = useState<DocumentOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [docs, setDocs] = useState<DocumentOut[]>([]);
  const [vaultLoading, setVaultLoading] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadVaultDocs = useCallback(
    async (signal?: AbortSignal) => {
      setVaultLoading(true);
      try {
        const res = await apiFetch<DocumentOut[]>(`/documents?tax_year=${taxYear}`, {
          session,
          onSessionUpdate,
          signal,
        });
        setDocs(res);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unable to load Evidence Vault.');
      } finally {
        setVaultLoading(false);
      }
    },
    [session, taxYear, onSessionUpdate],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadVaultDocs(controller.signal);
    return () => controller.abort();
  }, [loadVaultDocs, refreshTrigger]);

  const handleCapturePhoto = async () => {
    if (!cameraRef.current || !cameraReady) {
      setError('Camera sensor is still initializing. Wait a moment and retry.');
      return;
    }
    setError(null);
    setResultDoc(null);
    try {
      const pic = await cameraRef.current.takePictureAsync({
        quality: 0.85,
        skipProcessing: false,
      });
      await hapticSuccess();
      setStagedFile({
        uri: pic.uri,
        name: `taxpilot_scan_${Date.now()}.jpg`,
        mimeType: 'image/jpeg',
        isImage: true,
      });
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Failed to capture document image.');
    }
  };

  const handlePickDocument = async () => {
    setError(null);
    setResultDoc(null);
    try {
      const res = await DocumentPicker.getDocumentAsync({
        type: ['image/*', 'application/pdf', 'text/csv', '*/*'],
        copyToCacheDirectory: true,
        multiple: false,
      });
      if (res.canceled || !res.assets?.length) {
        return;
      }
      const asset = res.assets[0];
      const mime = asset.mimeType || 'application/octet-stream';
      await hapticSuccess();
      setStagedFile({
        uri: asset.uri,
        name: asset.name || `document_${Date.now()}`,
        mimeType: mime,
        sizeBytes: asset.size,
        isImage: mime.startsWith('image/'),
      });
      setMode('file');
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Unable to open Android document picker.');
    }
  };

  const handleUploadStaged = async () => {
    if (!stagedFile) return;
    setUploading(true);
    setError(null);
    try {
      const uploaded = await apiUploadFile<DocumentOut>(
        '/documents/upload',
        {
          uri: stagedFile.uri,
          name: stagedFile.name,
          mimeType: stagedFile.mimeType,
        },
        {
          tax_year: String(taxYear),
          doc_type: docType,
          bank_or_wallet: 'Unknown',
        },
        session,
        onSessionUpdate,
      );
      await hapticSuccess();
      setResultDoc(uploaded);
      setStagedFile(null);
      onDataMutated();
      await loadVaultDocs();
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Upload or OCR extraction failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    setDeletingId(docId);
    setError(null);
    try {
      await apiFetch(`/documents/${docId}`, {
        method: 'DELETE',
        session,
        onSessionUpdate,
      });
      await hapticSuccess();
      setConfirmDeleteId(null);
      if (resultDoc?.id === docId) setResultDoc(null);
      onDataMutated();
      await loadVaultDocs();
    } catch (err) {
      await hapticWarning();
      setError(err instanceof Error ? err.message : 'Failed to delete document.');
    } finally {
      setDeletingId(null);
    }
  };

  const cycleFlash = () => {
    void hapticTick();
    setFlash((prev) => (prev === 'off' ? 'on' : prev === 'on' ? 'auto' : 'off'));
  };

  const extractedFields = Object.entries(resultDoc?.extracted_json?.fields ?? {}).filter(
    ([, v]) => v.value !== null && String(v.value).trim() !== '',
  );
  const warnings = resultDoc?.extracted_json?.statutory_warnings ?? [];

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={
        mode === 'vault' ? (
          <RefreshControl
            refreshing={vaultLoading}
            onRefresh={() => void loadVaultDocs()}
            tintColor={Colors.emerald}
            colors={[Colors.emerald]}
          />
        ) : undefined
      }
    >
      <View style={styles.segmentSwitch}>
        {(
          [
            ['camera', 'Camera Scan', 'camera'],
            ['file', 'Pick File', 'file-plus'],
            ['vault', `Vault (${docs.length})`, 'shield'],
          ] as Array<[ScannerMode, string, keyof typeof Feather.glyphMap]>
        ).map(([m, label, icon]) => {
          const active = mode === m;
          return (
            <Pressable
              key={m}
              onPress={() => {
                void hapticTick();
                setMode(m);
              }}
              style={[styles.segBtn, active && styles.segBtnActive]}
            >
              <Feather
                name={icon}
                size={14}
                color={active ? Colors.emerald : Colors.inkMuted}
              />
              <Text style={[styles.segText, active && styles.segTextActive]}>{label}</Text>
            </Pressable>
          );
        })}
      </View>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}

      {resultDoc ? (
        <Card style={styles.resultCard}>
          <View style={styles.resultTop}>
            <View style={{ flex: 1, gap: 3 }}>
              <Text style={Typography.eyebrow}>AES-256-GCM Encrypted · Live Synced</Text>
              <Text style={styles.resultTitle} numberOfLines={1}>
                {resultDoc.original_filename}
              </Text>
            </View>
            <Badge
              label={resultDoc.ocr_status}
              tone={
                resultDoc.ocr_status === 'VERIFIED'
                  ? 'emerald'
                  : resultDoc.ocr_status === 'DUPLICATE'
                    ? 'crimson'
                    : 'amber'
              }
            />
          </View>

          <View style={styles.resultChips}>
            <Badge label={resultDoc.doc_type} tone="slate" />
            <Badge
              label={`TX Created: ${resultDoc.transactions_created}`}
              tone={resultDoc.transactions_created > 0 ? 'emerald' : 'neutral'}
            />
            <Badge label={`SHA ${resultDoc.sha256_hash.slice(0, 8)}`} tone="neutral" />
          </View>

          <ConfidenceMeter
            value={resultDoc.overall_confidence}
            label="Extraction Confidence"
          />

          {resultDoc.is_duplicate_of ? (
            <View style={styles.critBox}>
              <Feather name="copy" size={15} color={Colors.crimson} />
              <Text style={styles.critText}>
                {resultDoc.extracted_json?.duplicate_check?.reason ??
                  'Duplicate evidence detected; transaction creation skipped.'}
              </Text>
            </View>
          ) : null}

          {!resultDoc.arithmetic_valid && resultDoc.arithmetic_issues.length > 0 ? (
            <View style={styles.critBox}>
              <Feather name="alert-octagon" size={15} color={Colors.crimson} />
              <Text style={styles.critText}>{resultDoc.arithmetic_issues.join(' ')}</Text>
            </View>
          ) : null}

          {warnings.length > 0 ? (
            <View style={styles.warnBox}>
              <Feather name="alert-triangle" size={15} color={Colors.amber} />
              <Text style={styles.warnText}>{warnings.join(' ')}</Text>
            </View>
          ) : null}

          {extractedFields.length > 0 ? (
            <View style={styles.fieldsTable}>
              {extractedFields.map(([k, field]) => (
                <View key={k} style={styles.fieldRow}>
                  <Text style={styles.fieldKey}>{k.replace(/_/g, ' ')}</Text>
                  <View style={{ alignItems: 'flex-end' }}>
                    <Text style={styles.fieldVal}>{field.value}</Text>
                    <Text style={styles.fieldConf}>
                      {Math.round((field.confidence ?? 0) * 100)}% conf
                    </Text>
                  </View>
                </View>
              ))}
            </View>
          ) : null}

          <View style={styles.resultActions}>
            <Button
              label="View Updated Tax Status"
              icon="arrow-right"
              onPress={() => onNavigateTab('status')}
              style={{ flex: 1 }}
            />
            <Button
              label="Clear"
              variant="secondary"
              compact
              onPress={() => setResultDoc(null)}
            />
          </View>
        </Card>
      ) : null}

      {mode !== 'vault' ? (
        <View style={{ gap: Spacing.xs }}>
          <Text style={Typography.eyebrow}>Evidence Type (TY{taxYear})</Text>
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.typeRow}
          >
            {DOC_TYPE_OPTIONS.map((opt) => {
              const active = docType === opt.value;
              return (
                <Pressable
                  key={opt.value}
                  onPress={() => {
                    void hapticTick();
                    setDocType(opt.value);
                  }}
                  style={[styles.typeChip, active && styles.typeChipActive]}
                >
                  <Text style={[styles.typeChipText, active && styles.typeChipTextActive]}>
                    {opt.label}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
        </View>
      ) : null}

      {mode === 'camera' ? (
        stagedFile ? (
          <Card style={{ gap: Spacing.md }}>
            <SectionHeader eyebrow="Confirm Receipt Capture" title={stagedFile.name} />
            {stagedFile.isImage ? (
              <Image source={{ uri: stagedFile.uri }} style={styles.previewImg} resizeMode="cover" />
            ) : null}
            <View style={styles.stagedRow}>
              <Button
                label="Retake"
                icon="rotate-ccw"
                variant="secondary"
                disabled={uploading}
                onPress={() => setStagedFile(null)}
                style={{ flex: 1 }}
              />
              <Button
                label={uploading ? 'Running Local OCR...' : 'Extract & Save to Vault'}
                icon="upload-cloud"
                loading={uploading}
                onPress={() => void handleUploadStaged()}
                style={{ flex: 2 }}
              />
            </View>
          </Card>
        ) : !permission ? (
          <Card style={styles.permCard}>
            <ActivityIndicator size="small" color={Colors.emerald} />
            <Text style={styles.permSub}>Checking Android camera permission...</Text>
          </Card>
        ) : !permission.granted ? (
          <Card style={styles.permCard}>
            <View style={styles.permIconCircle}>
              <Feather name="camera-off" size={24} color={Colors.amber} />
            </View>
            <Text style={styles.permTitle}>Camera Permission Required</Text>
            <Text style={styles.permSub}>
              {permission.canAskAgain
                ? 'Grant camera access to photograph LESCO/PTCL WHT bills, bank e-PRCs, and donation receipts.'
                : 'Camera access was denied in Android permissions. Open App Settings to enable Camera, or pick a receipt directly from device files.'}
            </Text>
            <View style={styles.permActions}>
              {permission.canAskAgain ? (
                <Button
                  label="Allow Camera"
                  icon="camera"
                  onPress={() => void requestPermission()}
                  style={{ flex: 1 }}
                />
              ) : (
                <Button
                  label="Open Settings"
                  icon="settings"
                  onPress={() => void Linking.openSettings()}
                  style={{ flex: 1 }}
                />
              )}
              <Button
                label="Pick File Instead"
                icon="file-plus"
                variant="secondary"
                onPress={() => void handlePickDocument()}
                style={{ flex: 1 }}
              />
            </View>
          </Card>
        ) : (
          <Card style={styles.camCard}>
            <View style={styles.camFrame}>
              <CameraView
                ref={cameraRef}
                style={StyleSheet.absoluteFill}
                facing="back"
                flash={flash}
                onCameraReady={() => setCameraReady(true)}
              />
              <View style={styles.camTopOverlay}>
                <Badge
                  label={cameraReady ? 'Sensor Ready · OCR Offline' : 'Initializing...'}
                  tone={cameraReady ? 'emerald' : 'neutral'}
                />
                <Pressable onPress={cycleFlash} style={styles.flashPill}>
                  <Feather
                    name={flash === 'off' ? 'zap-off' : 'zap'}
                    size={13}
                    color={Colors.white}
                  />
                  <Text style={styles.flashText}>{flash.toUpperCase()}</Text>
                </Pressable>
              </View>
              <View style={styles.reticleBox} pointerEvents="none" />
              <Text style={styles.camHint}>
                Align full receipt / e-PRC within frame before capturing
              </Text>
            </View>

            <View style={styles.camFooter}>
              <Button
                label="File Picker"
                icon="folder"
                variant="secondary"
                compact
                onPress={() => void handlePickDocument()}
              />
              <Pressable
                onPress={() => void handleCapturePhoto()}
                accessibilityLabel="Capture WHT receipt photo"
                style={({ pressed }) => [
                  styles.shutterOuter,
                  pressed && { transform: [{ scale: 0.94 }] },
                ]}
              >
                <View style={styles.shutterInner}>
                  <Feather name="camera" size={20} color={Colors.white} />
                </View>
              </Pressable>
              <Button
                label="Vault"
                icon="shield"
                variant="secondary"
                compact
                onPress={() => setMode('vault')}
              />
            </View>
          </Card>
        )
      ) : null}

      {mode === 'file' ? (
        <Card style={{ gap: Spacing.md }}>
          <SectionHeader
            eyebrow="RapidOCR + PyMuPDF Pipeline"
            title="Select Receipt, PDF, e-PRC, or Bank CSV"
          />

          <Pressable
            onPress={() => void handlePickDocument()}
            style={({ pressed }) => [styles.dropZone, pressed && { opacity: 0.78 }]}
          >
            <View style={styles.dropIconCircle}>
              <Feather name="file-text" size={22} color={Colors.emerald} />
            </View>
            <Text style={styles.dropTitle}>
              {stagedFile ? 'Choose a Different Document' : 'Tap to Browse Android Storage'}
            </Text>
            <Text style={styles.dropSub}>
              Supports PNG/JPG camera photos, native/scanned PDFs, and 12-bank PKR CSV statements
            </Text>
          </Pressable>

          {stagedFile ? (
            <View style={styles.stagedCard}>
              {stagedFile.isImage ? (
                <Image
                  source={{ uri: stagedFile.uri }}
                  style={styles.previewImgCompact}
                  resizeMode="cover"
                />
              ) : null}
              <View style={styles.stagedMeta}>
                <Text style={styles.stagedName}>{stagedFile.name}</Text>
                <Text style={styles.stagedSub}>
                  {stagedFile.mimeType}
                  {stagedFile.sizeBytes
                    ? ` · ${(stagedFile.sizeBytes / 1024).toFixed(1)} KB`
                    : ''}
                </Text>
              </View>
              <View style={styles.stagedRow}>
                <Button
                  label="Clear"
                  variant="secondary"
                  disabled={uploading}
                  onPress={() => setStagedFile(null)}
                />
                <Button
                  label={uploading ? 'Encrypting & Extracting...' : 'Upload & Run OCR'}
                  icon="upload-cloud"
                  loading={uploading}
                  onPress={() => void handleUploadStaged()}
                  style={{ flex: 1 }}
                />
              </View>
            </View>
          ) : null}
        </Card>
      ) : null}

      {mode === 'vault' ? (
        vaultLoading && docs.length === 0 ? (
          <Card style={styles.permCard}>
            <ActivityIndicator size="small" color={Colors.emerald} />
            <Text style={styles.permSub}>Loading encrypted vault records...</Text>
          </Card>
        ) : docs.length === 0 ? (
          <EmptyState
            icon="shield"
            title="Evidence Vault is Empty"
            subtitle={`No encrypted files uploaded for TY${taxYear} yet. Scan a receipt or pick a CSV statement.`}
          />
        ) : (
          docs.map((doc) => {
            const confirming = confirmDeleteId === doc.id;
            return (
              <Card key={doc.id} style={styles.vaultCard}>
                <View style={styles.resultTop}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={styles.vaultName} numberOfLines={1}>
                      {doc.original_filename}
                    </Text>
                    <Text style={styles.vaultDate}>
                      {doc.doc_type} · {formatShortDate(doc.created_at)}
                    </Text>
                  </View>
                  <Badge
                    label={doc.ocr_status}
                    tone={
                      doc.ocr_status === 'VERIFIED'
                        ? 'emerald'
                        : doc.ocr_status === 'DUPLICATE'
                          ? 'crimson'
                          : 'amber'
                    }
                  />
                </View>

                <ConfidenceMeter
                  value={doc.overall_confidence}
                  label={`SHA ${doc.sha256_hash.slice(0, 10)}...`}
                />

                {confirming ? (
                  <View style={styles.stagedRow}>
                    <Button
                      label="Cancel"
                      variant="secondary"
                      compact
                      onPress={() => setConfirmDeleteId(null)}
                      style={{ flex: 1 }}
                    />
                    <Button
                      label="Confirm Delete"
                      icon="trash-2"
                      variant="danger"
                      compact
                      loading={deletingId === doc.id}
                      onPress={() => void handleDeleteDoc(doc.id)}
                      style={{ flex: 1 }}
                    />
                  </View>
                ) : (
                  <View style={{ flexDirection: 'row', justifyContent: 'flex-end' }}>
                    <Button
                      label="Delete"
                      icon="trash-2"
                      variant="secondary"
                      compact
                      onPress={() => setConfirmDeleteId(doc.id)}
                    />
                  </View>
                )}
              </Card>
            );
          })
        )
      ) : null}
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
  segmentSwitch: {
    flexDirection: 'row',
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    borderRadius: Radii.md,
    padding: 4,
    gap: 4,
  },
  segBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingVertical: 9,
    borderRadius: Radii.sm,
  },
  segBtnActive: {
    backgroundColor: Colors.emeraldSoft,
    borderWidth: 1,
    borderColor: Colors.emeraldBorder,
  },
  segText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkMuted,
  },
  segTextActive: {
    color: Colors.emerald,
    fontWeight: '700',
  },
  typeRow: {
    gap: Spacing.xs,
    paddingVertical: 2,
  },
  typeChip: {
    paddingHorizontal: 11,
    paddingVertical: 6,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
  },
  typeChipActive: {
    backgroundColor: Colors.emerald,
    borderColor: Colors.emerald,
  },
  typeChipText: {
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
  },
  typeChipTextActive: {
    color: Colors.white,
  },
  camCard: {
    padding: Spacing.sm,
    gap: Spacing.md,
  },
  camFrame: {
    height: 360,
    borderRadius: Radii.md,
    overflow: 'hidden',
    backgroundColor: '#0F172A',
    justifyContent: 'space-between',
    padding: Spacing.md,
  },
  camTopOverlay: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    zIndex: 2,
  },
  flashPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: 'rgba(17, 24, 39, 0.72)',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: Radii.pill,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.22)',
  },
  flashText: {
    color: Colors.white,
    fontSize: 11,
    fontWeight: '700',
  },
  reticleBox: {
    alignSelf: 'center',
    width: '88%',
    height: '62%',
    borderRadius: Radii.md,
    borderWidth: 1.5,
    borderColor: 'rgba(236, 253, 245, 0.7)',
    borderStyle: 'dashed',
  },
  camHint: {
    color: Colors.white,
    fontSize: 11,
    fontWeight: '600',
    textAlign: 'center',
    backgroundColor: 'rgba(17, 24, 39, 0.65)',
    alignSelf: 'center',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: Radii.pill,
  },
  camFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: Spacing.sm,
    paddingBottom: 4,
  },
  shutterOuter: {
    width: 64,
    height: 64,
    borderRadius: Radii.pill,
    borderWidth: 3,
    borderColor: Colors.emerald,
    padding: 4,
    alignItems: 'center',
    justifyContent: 'center',
  },
  shutterInner: {
    width: '100%',
    height: '100%',
    borderRadius: Radii.pill,
    backgroundColor: Colors.emerald,
    alignItems: 'center',
    justifyContent: 'center',
  },
  permCard: {
    alignItems: 'center',
    gap: Spacing.sm,
    paddingVertical: Spacing.xl,
  },
  permIconCircle: {
    width: 52,
    height: 52,
    borderRadius: Radii.pill,
    backgroundColor: Colors.amberSoft,
    borderWidth: 1,
    borderColor: Colors.amberBorder,
    alignItems: 'center',
    justifyContent: 'center',
  },
  permTitle: {
    fontSize: 17,
    fontWeight: '700',
    color: Colors.inkPrimary,
    textAlign: 'center',
  },
  permSub: {
    fontSize: 13,
    lineHeight: 19,
    color: Colors.inkSecondary,
    textAlign: 'center',
  },
  permActions: {
    flexDirection: 'row',
    gap: Spacing.sm,
    width: '100%',
    marginTop: Spacing.sm,
  },
  dropZone: {
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: Colors.emeraldBorder,
    backgroundColor: Colors.emeraldSoft,
    borderRadius: Radii.md,
    paddingVertical: Spacing.lg,
    paddingHorizontal: Spacing.base,
    alignItems: 'center',
    gap: 6,
  },
  dropIconCircle: {
    width: 44,
    height: 44,
    borderRadius: Radii.pill,
    backgroundColor: Colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 4,
  },
  dropTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.emeraldDark,
    textAlign: 'center',
  },
  dropSub: {
    fontSize: 12,
    lineHeight: 17,
    color: Colors.inkSecondary,
    textAlign: 'center',
  },
  previewImg: {
    width: '100%',
    height: 220,
    borderRadius: Radii.sm,
    backgroundColor: Colors.surfaceSubtle,
  },
  previewImgCompact: {
    width: '100%',
    height: 150,
    borderRadius: Radii.sm,
    backgroundColor: Colors.surfaceSubtle,
  },
  stagedCard: {
    gap: Spacing.sm,
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    padding: Spacing.md,
  },
  stagedMeta: {
    gap: 2,
  },
  stagedName: {
    fontSize: 14,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  stagedSub: {
    fontSize: 12,
    color: Colors.inkMuted,
  },
  stagedRow: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  resultCard: {
    gap: Spacing.md,
    borderColor: Colors.emeraldBorder,
  },
  resultTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
  },
  resultTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  resultChips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
  },
  critBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
    backgroundColor: Colors.crimsonSoft,
    borderWidth: 1,
    borderColor: Colors.crimsonBorder,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
  },
  critText: {
    flex: 1,
    fontSize: 12,
    lineHeight: 17,
    color: Colors.crimson,
    fontWeight: '600',
  },
  warnBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
    backgroundColor: Colors.amberSoft,
    borderWidth: 1,
    borderColor: Colors.amberBorder,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
  },
  warnText: {
    flex: 1,
    fontSize: 12,
    lineHeight: 17,
    color: Colors.amber,
    fontWeight: '500',
  },
  fieldsTable: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.borderHairline,
    paddingHorizontal: Spacing.md,
  },
  fieldRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.sm,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: Colors.borderHairline,
  },
  fieldKey: {
    flex: 1,
    fontSize: 12,
    fontWeight: '600',
    color: Colors.inkSecondary,
    textTransform: 'capitalize',
  },
  fieldVal: {
    fontSize: 13,
    fontWeight: '700',
    color: Colors.inkPrimary,
    fontVariant: ['tabular-nums'],
  },
  fieldConf: {
    fontSize: 10,
    color: Colors.inkMuted,
    fontVariant: ['tabular-nums'],
  },
  resultActions: {
    flexDirection: 'row',
    gap: Spacing.sm,
  },
  vaultCard: {
    gap: Spacing.sm,
  },
  vaultName: {
    fontSize: 14,
    fontWeight: '700',
    color: Colors.inkPrimary,
  },
  vaultDate: {
    fontSize: 12,
    color: Colors.inkMuted,
  },
});
