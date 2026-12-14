ALTER TABLE ui_import_receipts ADD COLUMN split TEXT NOT NULL DEFAULT 'development'
CHECK (split IN ('development','test','audit'));
