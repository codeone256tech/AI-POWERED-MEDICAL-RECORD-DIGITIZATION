import Tesseract from 'tesseract.js';

export interface ExtractedFields {
  patientName: string;
  age: string;
  gender: string;
  date: string;
  diagnosis: string;
  prescription: string;
}

export class OCRService {
  static async extractText(imageFile: File): Promise<string> {
    try {
      const result = await Tesseract.recognize(imageFile, 'eng', {
        logger: m => console.log(m)
      });
      
      // Post-process for medical handwriting
      let text = result.data.text;
      
      // Common OCR corrections for medical handwriting (safe subset)
      // NOTE: Avoid digit->letter replacements (e.g., 0->O, 5->S) to prevent corrupting numeric fields like age/BP.
      const safeReplacements: Array<[string, string]> = [
        ['rn', 'm'], // rn -> m
        ['vv', 'w'], // vv -> w
        ['ii', 'n'], // ii -> n
        ['cl', 'd'], // cl -> d
      ];

      // Apply corrections to alphabetic tokens only, preserving whitespace and punctuation
      const parts = text.split(/(\s+)/);
      for (let i = 0; i < parts.length; i++) {
        const token = parts[i];
        // Only attempt corrections on purely alphabetic tokens to avoid altering numbers/units
        if (/^[A-Za-z]+$/.test(token)) {
          let corrected = token;
          for (const [wrong, correct] of safeReplacements) {
            // Use case-sensitive replacement; we target typical lowercase mis-OCR
            corrected = corrected.replace(new RegExp(wrong, 'g'), correct);
          }
          parts[i] = corrected;
        }
      }
      text = parts.join('');
      
      return text;
    } catch (error) {
      console.error('OCR Error:', error);
      throw new Error('Failed to extract text from image');
    }
  }

  static extractFields(text: string): ExtractedFields {
    const lines = text.split('\n').map(line => line.trim()).filter(line => line.length > 0);
    
    const fields: ExtractedFields = {
      patientName: '',
      age: '',
      gender: '',
      date: '',
      diagnosis: '',
      prescription: ''
    };

    // Enhanced pattern matching for medical records with fuzzy matching
    const patterns = {
      name: /(?:name|patient|pt|mr|mrs|miss|dr)[:\s]*([a-zA-Z\s.'-]+)/i,
      age: /(?:age|yrs?|years?|y\/o|born)[:\s]*(\d{1,3}|[1-9]\d?)/i,
      gender: /(?:gender|sex|male|female|m\/f|patient)[:\s]*(male|female|m|f|man|woman)/i,
  // Remove unnecessary escapes inside the character class to satisfy linting
  date: /(?:date|visit|seen|examined|today)[:\s]*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})/i,
      diagnosis: /(?:diagnosis|dx|condition|problem|complain|chief|complaint|presenting)[:\s]*([^,\n\r]+)/i,
      prescription: /(?:prescription|rx|medication|medicine|drug|treatment|advised|prescribed)[:\s]*([^,\n\r]+)/i
    };

    // Extract using patterns
    for (const line of lines) {
      if (!fields.patientName && patterns.name.test(line)) {
        const match = line.match(patterns.name);
        if (match) fields.patientName = match[1].trim();
      }
      
      if (!fields.age && patterns.age.test(line)) {
        const match = line.match(patterns.age);
        if (match) fields.age = match[1].trim();
      }
      
      if (!fields.gender && patterns.gender.test(line)) {
        const match = line.match(patterns.gender);
        if (match) {
          const g = match[1].toLowerCase();
          fields.gender = g === 'm' || g === 'male' ? 'Male' : 'Female';
        }
      }
      
      if (!fields.date && patterns.date.test(line)) {
        const match = line.match(patterns.date);
        if (match) fields.date = match[1].trim();
      }
      
      if (!fields.diagnosis && patterns.diagnosis.test(line)) {
        const match = line.match(patterns.diagnosis);
        if (match) fields.diagnosis = match[1].trim();
      }
      
      if (!fields.prescription && patterns.prescription.test(line)) {
        const match = line.match(patterns.prescription);
        if (match) fields.prescription = match[1].trim();
      }
    }

    // Fallbacks: try to extract from unstructured text with simple context guards
    if (!fields.patientName) {
      // Look for capitalized name-like phrases (at least two words), avoid common medical headers
      const nameMatch = text.match(/\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b/);
      if (nameMatch) {
        const candidate = nameMatch[1];
        const forbidden = /(Blood|Pressure|Chief|Complaint|Date|Medical|Record|Diagnosis|Prescription|Doctor|Patient)/;
        if (!forbidden.test(candidate)) {
          fields.patientName = candidate;
        }
      }
    }

    if (!fields.age) {
      // Prefer age with explicit context like "Age: 45", "45 yrs", or "45 y/o"
      const withLabel = text.match(/(?:age[:\s]*)(\d{1,2}|100)\s*(?:y\/o|yrs?|years?)/i);
      const withUnits = withLabel || text.match(/\b(\d{1,2}|100)\s*(?:y\/o|yrs?|years?)\b/i);
      if (withUnits) fields.age = withUnits[1];
    }

    return fields;
  }

  static generatePatientId(patientName: string): string {
    const timestamp = Date.now().toString().slice(-6);
    const namePrefix = patientName.replace(/\s+/g, '').slice(0, 3).toUpperCase();
    return `${namePrefix}${timestamp}`;
  }
}