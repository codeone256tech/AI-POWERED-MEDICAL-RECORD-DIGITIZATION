import { useState, useEffect } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogTrigger, DialogHeader, DialogTitle, DialogFooter, DialogClose } from '@/components/ui/dialog';
// Removed Select-based gender input; using simple text input instead
import { Save, ArrowLeft, Loader2 } from 'lucide-react';
import { useToast } from '@/components/ui/use-toast';
import { apiService } from '@/services/apiService';
import ZoomableImage from './ZoomableImage';
import { useAuth } from '@/hooks/useAuth';

interface RecordFormProps {
  imageUrl?: string;
  onSaved: () => void;
  onBack: () => void;
}

export const RecordForm = ({ imageUrl, onSaved, onBack }: RecordFormProps) => {
  const { user } = useAuth();
  const { toast } = useToast();

  const fmtLocalDate = () => {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };

  const [fields, setFields] = useState({
    patientName: '',
    age: '',
    gender: '',
    date: fmtLocalDate(),
    diagnosis: '',
    prescription: '',
    medicalHistory: '',
    reasonForVisit: '',
    laboratoryResults: '',
    patientId: '',
    bloodPressure: '',
    weight: '',
    height: '',
    temperature: '',
    rawText: ''
  });

  const [confidences, setConfidences] = useState<{ [k: string]: number }>({});

  const [isSaving, setIsSaving] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);

  // Try to auto-detect or generate a patient identifier from OCR text
  const generatePatientIdFromOCR = (text: string) => {
    // common patterns: PID-12345, PID 12345, MRN: 12345, Patient ID: 12345
    const patterns = [/(PID[-:\s]*\d{3,})/i, /(MRN[-:\s]*\d{3,})/i, /Patient\s*ID[:\s]*(\w[-\w\d]*)/i, /(ID[:\s]*\d{3,})/i];
    for (const p of patterns) {
      const m = text.match(p);
      if (m) {
        // prefer a normalized 'PID-xxxxx' format when possible
        const found = m[0];
        const digits = found.match(/\d+/g)?.join('') || '';
        if (digits) return `PID-${digits}`;
        return found.replace(/\s+/g, '-');
      }
    }
    // fallback: deterministic short id using timestamp + random
    return `PID-${Date.now()}-${Math.floor(1000 + Math.random() * 9000)}`;
  };

  // For manual entry (no image OCR), auto-generate a Patient ID if missing
  useEffect(() => {
    if (!imageUrl && !fields.patientId) {
      setFields((prev) => ({ ...prev, patientId: generatePatientIdFromOCR('') }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imageUrl]);

  // Automatically call OCR when imageUrl changes (only when image is provided)
  useEffect(() => {
    const fetchOCR = async () => {
      if (!imageUrl) return;
      setIsProcessing(true);

      // Helper: try fetch(), otherwise fallback to loading into an <img> and drawing to canvas
      const fetchBlobFromUrl = async (url: string): Promise<Blob> => {
        try {
          const resp = await fetch(url, { cache: 'no-store' });
          if (resp.ok) return await resp.blob();
        } catch (e) {
          console.debug('fetch() failed, will try image->canvas fallback', e);
        }

        return await new Promise<Blob>((resolve, reject) => {
          const img = new Image();
          img.crossOrigin = 'anonymous';
          img.onload = () => {
            try {
              const canvas = document.createElement('canvas');
              canvas.width = img.naturalWidth || img.width;
              canvas.height = img.naturalHeight || img.height;
              const ctx = canvas.getContext('2d');
              if (!ctx) return reject(new Error('Canvas 2D context unavailable'));
              ctx.drawImage(img, 0, 0);
              canvas.toBlob((blob) => {
                if (blob) resolve(blob);
                else reject(new Error('Canvas toBlob produced null'));
              }, 'image/jpeg', 0.95);
            } catch (err) {
              reject(err);
            }
          };
          img.onerror = () => reject(new Error('Image load failed for fallback'));
          img.src = url;
        });
      };

      // Single retry wrapper for uploads
      const uploadWithRetry = async (file: File, attempts = 2): Promise<any> => {
        let lastErr: any = null;
        for (let i = 0; i < attempts; i++) {
          try {
            return await apiService.uploadFile(file);
          } catch (e: any) {
            lastErr = e;
            console.warn('uploadFile attempt failed', i + 1, e);
            // quick backoff
            await new Promise((r) => setTimeout(r, 300 * (i + 1)));
          }
        }
        throw lastErr;
      };

      try {
        const blob = await fetchBlobFromUrl(imageUrl);
        const file = new File([blob], 'scan.jpg', { type: blob.type || 'image/jpeg' });

        const ocrResult = await uploadWithRetry(file, 2);
        const extracted = ocrResult?.fields ?? (ocrResult ?? {});
        const conf = ocrResult?.confidence ?? {};

        setFields({
          patientName: extracted.patient_name || '',
          age: extracted.age ?? '',
          gender: extracted.sex || '',
          diagnosis: extracted.diagnosis || '',
          prescription: extracted.medications || '',
          medicalHistory: extracted.medical_history || '',
          reasonForVisit: extracted.reason_for_visit || '',
          laboratoryResults: extracted.laboratory_results || '',
          patientId: extracted.patient_id || extracted.patientId || '',
          bloodPressure: extracted.blood_pressure || extracted.bp || '',
          weight: extracted.weight || '',
          height: extracted.height || '',
          temperature: extracted.temperature || '',
          date: fmtLocalDate(),
          rawText: extracted.raw_text || extracted.rawText || ''
        });
        setConfidences(conf);

        toast({ title: 'OCR Complete', description: 'Medical record extracted successfully' });
        if (!extracted.patient_id && !extracted.patientId) {
          const gen = generatePatientIdFromOCR(extracted.raw_text || extracted.rawText || '');
          if (gen) setFields(prev => ({ ...prev, patientId: gen }));
        }
      } catch (err: any) {
        console.error('OCR failed:', err);
        const msg = (err && err.message) ? err.message : String(err);
        if (msg.toLowerCase().includes('failed to reach') || msg.toLowerCase().includes('network error') || msg.toLowerCase().includes('failed to fetch')) {
          toast({ title: 'OCR failed: Network/CORS', description: 'Could not reach OCR backend. Check that the API server is running and CORS/Access-Control-Allow-Origin is configured.', variant: 'destructive' });
        } else if (msg.toLowerCase().includes('unsupported file type') || msg.toLowerCase().includes('no file')) {
          toast({ title: 'OCR failed: Bad file', description: 'Uploaded file was rejected as unsupported by the server.', variant: 'destructive' });
        } else {
          toast({ title: 'OCR extraction failed', description: msg, variant: 'destructive' });
        }
      } finally {
        setIsProcessing(false);
      }
    };

    fetchOCR();
  }, [imageUrl, toast]);

  const handleSave = async () => {
    if (!user) return;

    if (!fields.patientName.trim()) {
      toast({ title: 'Error', description: 'Patient name is required', variant: 'destructive' });
      return;
    }

    setIsSaving(true);

    try {
      // Ensure backend-required raw_text is present (manual entry may not have OCR text)
      const rawTextToSave = (fields.rawText && fields.rawText.trim())
        ? fields.rawText.trim()
        : [
            `Patient ID: ${fields.patientId || 'N/A'}`,
            `Patient Name: ${fields.patientName}`,
            fields.age ? `Age: ${fields.age}` : null,
            fields.gender ? `Gender: ${fields.gender}` : null,
            fields.bloodPressure ? `Blood Pressure: ${fields.bloodPressure}` : null,
            fields.weight ? `Weight: ${fields.weight}` : null,
            fields.height ? `Height: ${fields.height}` : null,
            fields.temperature ? `Temperature: ${fields.temperature}` : null,
            `Date: ${fields.date}`,
            fields.diagnosis ? `Diagnosis: ${fields.diagnosis}` : null,
            fields.medicalHistory ? `Medical History: ${fields.medicalHistory}` : null,
            fields.reasonForVisit ? `Reason for Visit: ${fields.reasonForVisit}` : null,
            fields.laboratoryResults ? `Laboratory Results: ${fields.laboratoryResults}` : null,
            fields.prescription ? `Prescription: ${fields.prescription}` : null,
          ].filter(Boolean).join('\n');
      let imageStorageUrl = '';

      // Determine image URL to store:
      // - If imageUrl is a blob or data URL, upload and get server URL
      // - If imageUrl is already a server URL (absolute or relative), use it directly
      if (imageUrl) {
        if (imageUrl.startsWith('blob:') || imageUrl.startsWith('data:')) {
          // convert blob/data URL to file and upload
          if (imageUrl.startsWith('blob:')) {
            const response = await fetch(imageUrl);
            const blob = await response.blob();
            const file = new File([blob], `record_${Date.now()}.jpg`, { type: blob.type || 'image/jpeg' });
            const uploadResult = await apiService.uploadFile(file);
            imageStorageUrl = uploadResult.url || uploadResult.file_url || '';
          } else {
            // data URL (base64)
            try {
              const res = await fetch(imageUrl);
              const blob = await res.blob();
              const file = new File([blob], `record_${Date.now()}.jpg`, { type: blob.type || 'image/jpeg' });
              const uploadResult = await apiService.uploadFile(file);
              imageStorageUrl = uploadResult.url || uploadResult.file_url || '';
            } catch (e) {
              // fallback: leave imageStorageUrl empty
              console.error('Failed to convert data URL to file', e);
            }
          }
        } else if (imageUrl.startsWith('http') || imageUrl.startsWith('/')) {
          // Already a server-hosted URL or absolute URL - persist as-is
          imageStorageUrl = imageUrl;
        }
      }

      await apiService.createMedicalRecord({
        patient_name: fields.patientName,
        age: Number(fields.age) || undefined,
        sex: fields.gender,
        diagnosis: fields.diagnosis,
        medical_history: fields.medicalHistory || undefined,
        reason_for_visit: fields.reasonForVisit || undefined,
        laboratory_results: fields.laboratoryResults || undefined,
        medications: fields.prescription,
        patient_id: fields.patientId || undefined,
  blood_pressure: fields.bloodPressure || undefined,
        weight: fields.weight ? Number(fields.weight) : undefined,
        height: fields.height ? Number(fields.height) : undefined,
        temperature: fields.temperature ? Number(fields.temperature) : undefined,
        raw_text: rawTextToSave,
        image_url: imageStorageUrl,
        doctor_name: String(user.username ?? user.id ?? '')
      });

      toast({ title: 'Success', description: 'Medical record saved successfully' });
      onSaved();
    } catch (err) {
      console.error(err);
      toast({ title: 'Error', description: 'Failed to save medical record', variant: 'destructive' });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="w-full max-w-4xl mx-auto space-y-6">
      <div className="flex items-center gap-4">
        {imageUrl && (
          <Button variant="outline" onClick={onBack} className="bg-gradient-to-r from-primary to-accent hover:from-primary/90 hover:to-accent/90 text-white">
            <ArrowLeft className="mr-2 h-4 w-4" />
            Back
          </Button>
        )}
  <h2 className={`text-2xl font-bold ${imageUrl ? 'text-white' : ''}`}>{imageUrl ? 'Review & Edit Medical Record' : 'Manual Entry — Patient Record'}</h2>
      </div>

      {isProcessing ? (
        <div className="flex items-center justify-center gap-2 text-muted-foreground">
          <Loader2 className="animate-spin h-5 w-5" />
          Processing OCR...
        </div>
      ) : (
        <div className={imageUrl ? "grid grid-cols-1 lg:grid-cols-3 gap-6" : "grid grid-cols-1 gap-6"}>
          <Card className={imageUrl ? 'lg:col-span-2' : undefined}>
            <CardHeader>
              <CardTitle>{imageUrl ? 'Extracted Information' : 'Enter Patient Details'}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              

              <div className="space-y-2">
                <Label htmlFor="patientName">Patient Name</Label>
                <div className="flex items-center gap-2">
                  <Input
                    id="patientName"
                    value={fields.patientName}
                    onChange={(e) => setFields({ ...fields, patientName: e.target.value })}
                    placeholder="Enter patient name"
                  />
                  {confidences.patient_name !== undefined && confidences.patient_name < 60 && (
                    <span className="text-xs text-yellow-700 bg-yellow-100 px-2 py-1 rounded">Low confidence</span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-2">
                  <Label htmlFor="patientId">Patient ID</Label>
                  <Input
                    id="patientId"
                    value={fields.patientId}
                    onChange={(e) => setFields({ ...fields, patientId: e.target.value })}
                    placeholder={imageUrl ? "Auto-generated or extracted ID" : "Enter patient ID"}
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="age">Age</Label>
                  <Input
                    id="age"
                    type="number"
                    value={fields.age}
                    onChange={(e) => setFields({ ...fields, age: e.target.value })}
                    placeholder="Age"
                  />
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="gender">Gender</Label>
                <Input
                  id="gender"
                  value={fields.gender}
                  onChange={(e) => setFields({ ...fields, gender: e.target.value })}
                  placeholder={imageUrl ? "Extracted gender" : "Enter gender (e.g., Male)"}
                />
              </div>

              <div className="grid grid-cols-2 gap-4 mt-4">
                <div className="space-y-2">
                  <Label htmlFor="weight">Weight</Label>
                  <Input
                    id="weight"
                    value={fields.weight}
                    onChange={(e) => setFields({ ...fields, weight: e.target.value })}
                    placeholder="e.g. 82 kg"
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="height">Height</Label>
                  <Input
                    id="height"
                    value={fields.height}
                    onChange={(e) => setFields({ ...fields, height: e.target.value })}
                    placeholder="e.g. 180 cm"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 mt-4">
                <div className="space-y-2">
                  <Label htmlFor="bloodPressure">Blood Pressure</Label>
                  <Input
                    id="bloodPressure"
                    value={fields.bloodPressure}
                    onChange={(e) => setFields({ ...fields, bloodPressure: e.target.value })}
                    placeholder="e.g. 120/80"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="temperature">Temperature</Label>
                  <Input
                    id="temperature"
                    value={fields.temperature}
                    onChange={(e) => setFields({ ...fields, temperature: e.target.value })}
                    placeholder="e.g. 37.0"
                  />
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="date">Date</Label>
                <Input
                  id="date"
                  type="date"
                  value={fields.date}
                  onChange={(e) => setFields({ ...fields, date: e.target.value })}
                  readOnly
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="diagnosis">Diagnosis</Label>
                <Textarea
                  id="diagnosis"
                  value={fields.diagnosis}
                  onChange={(e) => setFields({ ...fields, diagnosis: e.target.value })}
                  rows={3}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="medicalHistory">Medical History</Label>
                <Textarea
                  id="medicalHistory"
                  value={fields.medicalHistory}
                  onChange={(e) => setFields({ ...fields, medicalHistory: e.target.value })}
                  rows={3}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="reasonForVisit">Reason for Visit</Label>
                <Textarea
                  id="reasonForVisit"
                  value={fields.reasonForVisit}
                  onChange={(e) => setFields({ ...fields, reasonForVisit: e.target.value })}
                  rows={3}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="laboratoryResults">Laboratory Results</Label>
                <Textarea
                  id="laboratoryResults"
                  value={fields.laboratoryResults}
                  onChange={(e) => setFields({ ...fields, laboratoryResults: e.target.value })}
                  rows={3}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="prescription">Prescription</Label>
                <Textarea
                  id="prescription"
                  value={fields.prescription}
                  onChange={(e) => setFields({ ...fields, prescription: e.target.value })}
                  rows={3}
                />
              </div>
            </CardContent>
          </Card>

          {imageUrl && (
          <Card className="lg:col-span-1 max-h-[80vh] overflow-hidden">
            <CardHeader className="py-3">
              <CardTitle className="text-sm">Original Image</CardTitle>
            </CardHeader>
            <CardContent className="pt-0 pb-3">
              <ZoomableImage
                src={imageUrl}
                alt="Medical Record"
                initialScale={1.6}
                showToolbar={true}
                viewerClassName="w-full h-[70vh] overflow-hidden flex items-center justify-center bg-muted rounded"
              />
            </CardContent>
          </Card>
          )}
        </div>
      )}

      <div className="flex justify-end">
        <Button onClick={handleSave} disabled={isSaving || isProcessing}>
          {isSaving ? (
            <>
              <Save className="mr-2 h-4 w-4 animate-spin" />
              Saving...
            </>
          ) : (
            <>
              <Save className="mr-2 h-4 w-4" />
              Save Record
            </>
          )}
        </Button>
      </div>
    </div>
  );
};
