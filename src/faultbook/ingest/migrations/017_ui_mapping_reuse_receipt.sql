ALTER TABLE ui_import_receipts ADD COLUMN mapping_reuse_unavailable TEXT
CHECK (mapping_reuse_unavailable IN (
    'mapping_too_large','template_shape_incomplete','mapping_not_displayable'
));
