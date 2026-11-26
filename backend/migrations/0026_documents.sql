CREATE TABLE documents (
    document_id TEXT PRIMARY KEY NOT NULL,
    category_id TEXT NOT NULL REFERENCES course_categories(category_id),
    uploaded_by TEXT NOT NULL REFERENCES users(user_id),
    title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 200),
    original_filename TEXT NOT NULL CHECK(length(original_filename) BETWEEN 1 AND 255),
    oss_bucket TEXT NOT NULL CHECK(length(oss_bucket)>0),
    oss_object_key TEXT NOT NULL CHECK(length(oss_object_key)>0),
    file_sha256 TEXT NOT NULL CHECK(length(file_sha256)=64 AND file_sha256 NOT GLOB '*[^0-9a-f]*'),
    size_bytes INTEGER NOT NULL CHECK(size_bytes>0),
    pending_section_id TEXT REFERENCES sections(section_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(oss_bucket,oss_object_key)
) STRICT;
CREATE INDEX documents_category ON documents(category_id,created_at,document_id);
CREATE INDEX documents_pending_section ON documents(pending_section_id);

CREATE TABLE section_documents (
    section_id TEXT NOT NULL REFERENCES sections(section_id) ON DELETE CASCADE,
    document_id TEXT NOT NULL REFERENCES documents(document_id),
    sort_order INTEGER NOT NULL CHECK(sort_order>0),
    PRIMARY KEY(section_id,document_id)
) STRICT;
CREATE INDEX section_documents_order ON section_documents(section_id,sort_order,document_id);
CREATE INDEX section_documents_resource ON section_documents(document_id);
