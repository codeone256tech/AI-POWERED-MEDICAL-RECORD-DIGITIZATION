-- Migration: Add date_of_birth, medical_history, reason_for_visit, laboratory_results to medical_records

ALTER TABLE medical_records
  ADD COLUMN date_of_birth DATE NULL,
  ADD COLUMN medical_history TEXT NULL,
  ADD COLUMN reason_for_visit TEXT NULL,
  ADD COLUMN laboratory_results TEXT NULL;
