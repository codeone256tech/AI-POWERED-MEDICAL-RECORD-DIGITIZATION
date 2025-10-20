import { useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { Auth } from '@/components/Auth';
import { Dashboard } from '@/components/Dashboard';
import { AdminDashboard } from '@/components/AdminDashboard';
import { Scanner } from '@/components/Scanner';
import { RecordForm } from '@/components/RecordForm';
import { NewRecord } from '@/components/pages/NewRecord';
import { isAdmin } from '@/hooks/roleUtils';

type AppState = 'dashboard' | 'newRecord' | 'reviewing';

const Index = () => {
  const { user, loading, userRole } = useAuth();
  const [appState, setAppState] = useState<AppState>('dashboard');
  const [extractedData, setExtractedData] = useState<{
    text: string;
    imageUrl?: string;
  } | null>(null);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="animate-spin rounded-full h-32 w-32 border-b-2 border-primary"></div>
      </div>
    );
  }

  if (!user) {
    return <Auth />;
  }

  const handleExtracted = (text: string, imageUrl?: string) => {
    setExtractedData({ text, imageUrl });
    setAppState('reviewing');
  };

  const handleSaved = () => {
    setAppState('dashboard');
    setExtractedData(null);
  };

  const handleBack = () => {
    if (appState === 'reviewing') {
      setAppState('newRecord');
    } else {
      setAppState('dashboard');
    }
  };

  return (
    <div className="min-h-screen bg-background">
      {appState === 'dashboard' && isAdmin(userRole) && (
        <AdminDashboard />
      )}
      
      {appState === 'dashboard' && !isAdmin(userRole) && (
        <Dashboard onNewScan={() => setAppState('newRecord')} />
      )}
      
      {appState === 'newRecord' && (
        <NewRecord onExtracted={handleExtracted} onBack={() => setAppState('dashboard')} />
      )}
      
      {appState === 'reviewing' && extractedData && (
        <div
          className="min-h-screen p-4 md:p-6 relative"
          style={{
            backgroundImage: `url(${new URL('../assets/all page Background.png', import.meta.url).href})`,
            backgroundSize: 'cover',
            backgroundPosition: 'center',
            backgroundRepeat: 'no-repeat',
          }}
        >
          <div className="absolute inset-0 bg-black/30 pointer-events-none" aria-hidden="true" />
          <div className="relative z-10">
            <RecordForm
              imageUrl={extractedData.imageUrl}
              onSaved={handleSaved}
              onBack={handleBack}
            />
          </div>
        </div>
      )}
    </div>
  );
};

export default Index;
