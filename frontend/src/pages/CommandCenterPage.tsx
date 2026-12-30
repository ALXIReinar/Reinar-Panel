import { PageHeader } from '@/components/common/PageHeader';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { CoreUserActionTab } from '@/features/cmd-center/CoreUserActionTab';
import { RemoteExecuteTab } from '@/features/cmd-center/RemoteExecuteTab';
import { Terminal, UserCog } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

export default function CommandCenterPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get('tab') === 'user-action' ? 'user-action' : 'remote-execute';

  return (
    <div className="space-y-4">
      <PageHeader title={t('cmdCenter.title')} description={t('cmdCenter.description')} />

      <Tabs
        value={activeTab}
        onValueChange={(next) => {
          const nextParams = new URLSearchParams(searchParams);
          if (next === 'user-action') {
            nextParams.set('tab', 'user-action');
          } else {
            nextParams.delete('tab');
          }
          setSearchParams(nextParams, { replace: true });
        }}
      >
        <TabsList>
          <TabsTrigger value="remote-execute">
            <Terminal className="size-4" aria-hidden="true" />
            {t('cmdCenter.tabs.remoteExecute')}
          </TabsTrigger>
          <TabsTrigger value="user-action">
            <UserCog className="size-4" aria-hidden="true" />
            {t('cmdCenter.tabs.coreUserAction')}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="remote-execute">
          <RemoteExecuteTab />
        </TabsContent>
        <TabsContent value="user-action">
          <CoreUserActionTab
            initialUserSubId={searchParams.get('user_sub_id') ?? ''}
            initialUuid={searchParams.get('uuid') ?? ''}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
