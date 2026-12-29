import type { PhysicalNodeListItem } from '@/api/dto/nodes';
import { isApiError } from '@/api/errors';
import { useCreateNode, useUpdateNode } from '@/api/nodes';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { NodeFormFields } from '@/features/nodes/NodeFormFields';
import { type NodeFormValues, buildNodeUpdatePayload } from '@/features/nodes/vnodePayload';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertCircle, Loader2 } from 'lucide-react';
import { useEffect, useMemo } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { z } from 'zod';

interface NodeFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editingNode: PhysicalNodeListItem | null;
}

const TITLE_REGEX = /^[\p{L}\p{N}_ .-]+$/u;

export function NodeFormDialog({ open, onOpenChange, editingNode }: NodeFormDialogProps) {
  const { t } = useTranslation();
  const createNode = useCreateNode();
  const updateNode = useUpdateNode();
  const isEdit = editingNode !== null;

  const schema = useMemo(
    () =>
      z.object({
        title: z
          .string()
          .trim()
          .min(1, t('nodes.form.validation.titleRequired'))
          .max(64, t('nodes.form.validation.titleRequired'))
          .regex(TITLE_REGEX, t('nodes.form.validation.titlePattern')),
        ip: z.string().trim().min(3, t('nodes.form.validation.ipRequired')),
        private_ip: z.string().trim().min(3, t('nodes.form.validation.privateIpRequired')),
        api_port: z.coerce
          .number()
          .int()
          .min(1, t('nodes.form.validation.portRange'))
          .max(65535, t('nodes.form.validation.portRange')),
        is_active: z.boolean(),
        country_code: z.string().max(2).optional(),
      }),
    [t],
  );

  const form = useForm<NodeFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      title: '',
      ip: '',
      private_ip: '',
      api_port: 8443,
      is_active: true,
      country_code: '',
    },
  });

  useEffect(() => {
    if (!open) {
      return;
    }
    createNode.reset();
    updateNode.reset();
    if (editingNode) {
      form.reset({
        title: editingNode.title ?? '',
        ip: editingNode.ip,
        private_ip: editingNode.private_ip ?? '',
        api_port: editingNode.api_port,
        is_active: editingNode.is_active,
        country_code: editingNode.country_code ?? '',
      });
    } else {
      form.reset({
        title: '',
        ip: '',
        private_ip: '',
        api_port: 8443,
        is_active: true,
        country_code: '',
      });
    }
  }, [open, editingNode, form.reset, createNode.reset, updateNode.reset]);

  const mutationError = isEdit ? updateNode.error : createNode.error;
  const isPending = isEdit ? updateNode.isPending : createNode.isPending;

  async function onSubmit(values: NodeFormValues) {
    try {
      if (editingNode) {
        const diff = buildNodeUpdatePayload(editingNode, values);
        if (!diff) {
          toast.info(t('nodes.form.noChanges'), { duration: 2500 });
          return;
        }
        await updateNode.mutateAsync({ nodeId: editingNode.id, body: diff });
        toast.success(t('nodes.form.updateSuccess'), { duration: 3000 });
      } else {
        const created = await createNode.mutateAsync({
          title: values.title,
          ip: values.ip,
          private_ip: values.private_ip,
          api_port: values.api_port,
          is_active: values.is_active,
          country_code: values.country_code?.trim().toUpperCase() || null,
        });
        toast.success(
          t('nodes.form.createSuccess', { name: created.node_name, id: created.node_id }),
          { duration: 3500 },
        );
      }
      onOpenChange(false);
    } catch (err) {
      if (isApiError(err) && err.fieldErrors) {
        for (const [field, msg] of Object.entries(err.fieldErrors)) {
          if (
            field === 'title' ||
            field === 'ip' ||
            field === 'private_ip' ||
            field === 'api_port' ||
            field === 'country_code'
          ) {
            form.setError(field, { message: msg });
          }
        }
      }
    }
  }

  const apiErr = isApiError(mutationError) ? mutationError : null;
  const errTitle =
    apiErr?.status === 502
      ? t('nodes.form.unreachableTitle')
      : apiErr?.status === 400
        ? t('nodes.form.unexpectedResponseTitle')
        : apiErr?.status === 409
          ? t('nodes.form.conflictTitle')
          : t('errors.generic');

  const extraErrDetail =
    apiErr?.details && typeof apiErr.details.err_message === 'string'
      ? apiErr.details.err_message
      : apiErr?.details && apiErr.details.node_resp !== undefined
        ? JSON.stringify(apiErr.details.node_resp)
        : null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {isEdit ? t('nodes.form.editTitle') : t('nodes.form.createTitle')}
          </DialogTitle>
          <DialogDescription>
            {isEdit ? t('nodes.form.editDescription') : t('nodes.form.createDescription')}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          {mutationError ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <div className="space-y-1">
                <AlertTitle>{errTitle}</AlertTitle>
                <AlertDescription>{mutationError.message}</AlertDescription>
                {extraErrDetail ? (
                  <p className="font-mono text-xs text-primary/90 break-all">{extraErrDetail}</p>
                ) : null}
                {apiErr?.status === 409 ? (
                  <p className="text-xs text-secondary">{t('nodes.form.conflictHint')}</p>
                ) : null}
              </div>
            </Alert>
          ) : null}

          <NodeFormFields
            register={form.register}
            control={form.control}
            errors={form.formState.errors}
            disabled={isPending}
          />

          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={isPending}
              onClick={() => onOpenChange(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={isPending || (isEdit && !form.formState.isDirty)}>
              {isPending ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
              {isPending
                ? isEdit
                  ? t('nodes.form.saving')
                  : t('nodes.form.connecting')
                : isEdit
                  ? t('common.save')
                  : t('common.create')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
