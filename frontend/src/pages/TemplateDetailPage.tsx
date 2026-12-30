import { isApiError } from '@/api/errors';
import { useInstancesList, useReinitNode } from '@/api/nodes';
import { type TemplateWarning, useDeleteTemplate, useTemplateDetail } from '@/api/templates';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { ErrorState } from '@/components/common/ErrorState';
import { UnsavedChangesGuard } from '@/components/common/UnsavedChangesGuard';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { TemplateAcceptedBadge, TemplateOriginBadge } from '@/features/templates/TemplateBadges';
import { TemplateDuplicateDialog } from '@/features/templates/TemplateDuplicateDialog';
import {
  type StageKey,
  TemplateEditorShell,
  type TemplateEditorShellHandle,
} from '@/features/templates/TemplateEditorShell';
import { SYSTEM_TEMPLATE_STATUS } from '@/features/templates/templateValidation';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Copy,
  Info,
  Lock,
  RefreshCw,
  RotateCcw,
  Save,
  Trash2,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';
import { toast } from 'sonner';

function TemplateDetailWorkspace({ tmpId }: { tmpId: number }) {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const query = useTemplateDetail(tmpId);
  const instancesQuery = useInstancesList({
    tmpId,
    limit: 100,
    enabled: tmpId > 0,
  });
  const deleteMutation = useDeleteTemplate();
  const reinitNode = useReinitNode();

  const shellRef = useRef<TemplateEditorShellHandle | null>(null);
  const [activeStage, setActiveStage] = useState<StageKey>('general');
  const [saveVersion, setSaveVersion] = useState(0);
  const [editorState, setEditorState] = useState({
    mainDirty: false,
    injectorsDirty: false,
    canSave: false,
    isSaving: false,
  });
  const [deleted, setDeleted] = useState(false);
  const [dupOpen, setDupOpen] = useState(false);
  const [reloadingId, setReloadingId] = useState<number | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [reminders, setReminders] = useState<{
    changedScripts: boolean;
    changedUrlTmp: boolean;
    warnings: TemplateWarning[];
  } | null>(null);

  const handleStateChange = useCallback(
    (next: {
      mainDirty: boolean;
      injectorsDirty: boolean;
      canSave: boolean;
      isSaving: boolean;
    }) => {
      setEditorState(next);
    },
    [],
  );

  useEffect(() => {
    if (deleted) {
      navigate('/templates');
    }
  }, [deleted, navigate]);

  const attachedInstances = instancesQuery.data?.protocols ?? [];
  const anyDirty = editorState.mainDirty || editorState.injectorsDirty;

  async function handleReloadAttached(nodeId: number, npId: number, title: string) {
    setReloadingId(npId);
    try {
      await reinitNode.mutateAsync({ nodeId, nodeProtoIds: [npId] });
      toast.success(t('instances.reloadSuccess', { title }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('instances.reloadFailed', { title }));
    } finally {
      setReloadingId(null);
    }
  }

  if (query.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <ErrorState
        title={t('templates.errors.loadDetail')}
        message={query.error?.message ?? t('errors.notFound')}
        onRetry={() => void query.refetch()}
      />
    );
  }

  const template = query.data;
  const readOnly = template.status === SYSTEM_TEMPLATE_STATUS;
  // Major-3: ключ только по id + saveVersion (не dataUpdatedAt!), чтобы фоновый refetch не стирал правки
  const shellKey = `${template.id}-${saveVersion}`;

  async function handleConfirmDelete() {
    setDeleteError(null);
    try {
      await deleteMutation.mutateAsync(template.id);
      toast.success(t('templates.toasts.deleted', { title: template.title }));
      setDeleteOpen(false);
      setDeleted(true);
    } catch (err) {
      setDeleteError(
        isApiError(err) && err.status === 409
          ? t('templates.errors.deleteInUse', { message: err.message })
          : err instanceof Error
            ? err.message
            : t('errors.generic'),
      );
      setDeleteOpen(false);
    }
  }

  return (
    <div className="space-y-4">
      <UnsavedChangesGuard when={anyDirty && !deleted} />

      {/* P1 #10: Единая sticky-шапка редактора шаблонов (без backdrop-blur) */}
      <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface px-4 py-3 shadow-sm">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-tight text-primary">
              {template.title}
            </h1>
            <span className="font-mono text-xs text-muted tabular-nums">#{template.id}</span>
            {editorState.mainDirty ? (
              <Badge variant="warn">{t('templates.editor.unsaved')}</Badge>
            ) : null}
            {editorState.injectorsDirty ? (
              <Badge variant="info">{t('templates.editor.injectorsUnsaved')}</Badge>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="info">{template.core_title}</Badge>
            <TemplateOriginBadge status={template.status} />
            <TemplateAcceptedBadge isAccepted={template.is_accepted} />
            {attachedInstances.length > 0 ? (
              <span className="text-xs text-secondary">
                · {t('templates.detail.usedBy', { count: attachedInstances.length })}
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" size="sm" asChild>
            <Link to="/templates">
              <ArrowLeft className="size-4" aria-hidden="true" />
              {t('common.back')}
            </Link>
          </Button>
          {!readOnly ? (
            <>
              <Button type="button" variant="secondary" size="sm" onClick={() => setDupOpen(true)}>
                <Copy className="size-3.5" aria-hidden="true" />
                {t('templates.actions.duplicate')}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!editorState.mainDirty || editorState.isSaving}
                onClick={() => shellRef.current?.reset()}
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                {t('common.reset')}
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={!editorState.canSave || editorState.isSaving}
                onClick={() => shellRef.current?.save()}
              >
                <Save className="size-3.5" aria-hidden="true" />
                {t('common.save')}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="border-status-error/40 text-status-error hover:bg-status-error-bg hover:text-status-error"
                onClick={() => setDeleteOpen(true)}
              >
                <Trash2 className="size-3.5" aria-hidden="true" />
                {t('common.delete')}
              </Button>
            </>
          ) : null}
        </div>
      </div>

      {readOnly ? (
        <Alert variant="info">
          <Lock className="size-4" aria-hidden="true" />
          <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
            <div>
              <AlertTitle>{t('templates.editor.systemReadOnlyTitle')}</AlertTitle>
              <AlertDescription>{t('templates.editor.systemReadOnlyDescription')}</AlertDescription>
            </div>
            <Button type="button" size="sm" onClick={() => setDupOpen(true)}>
              {t('templates.actions.duplicateToEdit')}
            </Button>
          </div>
        </Alert>
      ) : null}

      {deleteError ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <AlertDescription>{deleteError}</AlertDescription>
        </Alert>
      ) : null}

      {reminders && reminders.warnings.length > 0 ? (
        <Alert variant="warn">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <div className="min-w-0 space-y-1">
            <AlertTitle>{t('templates.warnings.unknownPlaceholdersTitle')}</AlertTitle>
            <AlertDescription className="space-y-1 text-sm">
              {reminders.warnings.map((w) => (
                <div key={`${w.field}:${w.token}`} className="flex flex-wrap items-center gap-1.5">
                  <code className="rounded bg-status-error-bg px-1.5 py-0.5 font-mono text-xs font-semibold text-status-error">
                    {`{${w.token}}`}
                  </code>
                  <span>{w.message}</span>
                </div>
              ))}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      {/* После правок шаблона явно показываем все инстансы, которые его используют (H-06) */}
      {reminders?.changedScripts || reminders?.changedUrlTmp ? (
        <Alert variant="warn" className="flex-col items-stretch gap-3">
          <div className="flex items-start gap-2.5">
            <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <div className="space-y-0.5">
              <AlertTitle>
                {reminders.changedScripts
                  ? t('templates.reminders.scriptsTitle')
                  : t('templates.reminders.urlTmpTitle')}
              </AlertTitle>
              <AlertDescription>
                {reminders.changedScripts
                  ? t('templates.reminders.scriptsDescription')
                  : t('templates.reminders.urlTmpDescription')}
              </AlertDescription>
            </div>
          </div>

          {attachedInstances.length > 0 ? (
            <div className="space-y-1.5 rounded-md border border-border-subtle bg-surface p-3">
              <div className="text-xs font-semibold text-secondary">
                {t('templates.reminders.affectedHeading', { count: attachedInstances.length })}
              </div>
              <div className="divide-y divide-border-subtle">
                {attachedInstances.map((vn) => (
                  <div
                    key={vn.node_proto_id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"
                  >
                    <div className="flex items-center gap-2">
                      <Link
                        to={`/vnodes/${vn.node_proto_id}`}
                        className="font-medium text-primary hover:text-brand-primary hover:underline"
                      >
                        #{vn.node_proto_id} {vn.title}
                      </Link>
                      <span className="font-mono text-xs text-muted">
                        ({vn.node_title ?? vn.node_ip})
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Button asChild size="sm" variant="ghost">
                        <Link to={`/vnodes/${vn.node_proto_id}/config`}>
                          {t('templates.reminders.configButton')}
                        </Link>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={reloadingId === vn.node_proto_id || !vn.node_private_ip}
                        onClick={() =>
                          void handleReloadAttached(vn.node_id, vn.node_proto_id, vn.title)
                        }
                      >
                        <RefreshCw
                          className={
                            reloadingId === vn.node_proto_id ? 'size-3.5 animate-spin' : 'size-3.5'
                          }
                          aria-hidden="true"
                        />
                        {t('templates.reminders.reloadButton')}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted">{t('templates.reminders.noAffectedInstances')}</p>
          )}
        </Alert>
      ) : null}

      <TemplateEditorShell
        key={shellKey}
        shellRef={shellRef}
        template={template}
        readOnly={readOnly}
        activeStage={activeStage}
        onStageChange={setActiveStage}
        onStateChange={handleStateChange}
        onSaved={(flags) => {
          setReminders(flags);
          setSaveVersion((v) => v + 1);
        }}
      />

      <TemplateDuplicateDialog
        open={dupOpen}
        onOpenChange={setDupOpen}
        sourceId={template.id}
        sourceTitle={template.title}
        sourceDetail={template}
      />

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('templates.dialogs.deleteTitle', { title: template.title })}
        description={t('templates.dialogs.deleteDescription')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}

export default function TemplateDetailPage() {
  const { t } = useTranslation();
  const { tmpId: rawId } = useParams();
  const tmpId = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;

  if (tmpId === null) {
    return (
      <ErrorState
        title={t('templates.errors.invalidId')}
        message={t('templates.errors.invalidIdHint')}
      />
    );
  }

  // Major-3: key={tmpId} сбрасывает весь локальный стейт при переходе между шаблонами
  return <TemplateDetailWorkspace key={tmpId} tmpId={tmpId} />;
}
