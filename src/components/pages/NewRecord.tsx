import { useState } from 'react';
import { Scanner } from '@/components/Scanner';
import { RecordForm } from '@/components/RecordForm';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ArrowLeft, FileEdit, ScanLine } from 'lucide-react';

interface NewRecordProps {
  onExtracted: (text: string, imageUrl?: string) => void;
  onBack: () => void;
}

export const NewRecord = ({ onExtracted, onBack }: NewRecordProps) => {
  const [activeTab, setActiveTab] = useState<'scan' | 'manual'>('scan');

  return (
    <div
      className="min-h-screen p-4 md:p-6 relative"
      style={{
        backgroundImage: `url(${new URL('../../assets/all page Background.png', import.meta.url).href})`,
        backgroundSize: 'cover',
        backgroundPosition: 'center',
        backgroundRepeat: 'no-repeat',
      }}
    >
      <div className="absolute inset-0 bg-black/30 pointer-events-none" aria-hidden="true" />
      <div className="relative max-w-6xl mx-auto space-y-6 z-10">
        <div className="flex items-center gap-4">
          <Button variant="outline" onClick={onBack} className="bg-gradient-to-r from-primary to-accent hover:from-primary/90 hover:to-accent/90 text-white">
            <ArrowLeft className="mr-2 h-4 w-4" />
            Dashboard
          </Button>
          <h2 className="text-2xl font-bold text-white">New Record</h2>
        </div>

        <Card className="backdrop-blur supports-backdrop-blur:bg-white/50">
          <CardContent>
            <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as any)}>
              <TabsList className="grid grid-cols-2 w-full">
                <TabsTrigger value="scan" className="flex items-center gap-2">
                  <ScanLine className="h-4 w-4" />
                  Scan/Upload Image
                </TabsTrigger>
                <TabsTrigger value="manual" className="flex items-center gap-2">
                  <FileEdit className="h-4 w-4" />
                  Manual Entry
                </TabsTrigger>
              </TabsList>

              <TabsContent value="scan" className="mt-4">
                <Scanner onExtracted={onExtracted} onBack={onBack} />
              </TabsContent>

              <TabsContent value="manual" className="mt-4">
                <RecordForm onSaved={onBack} onBack={onBack} />
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default NewRecord;
