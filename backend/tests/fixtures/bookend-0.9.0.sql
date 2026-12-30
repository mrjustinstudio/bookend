-- A database made by Bookend 0.9.0 (its own tables, with made-up rows), for
-- tests/test_migrations.py: every later Bookend must open it and bring it up to date.
-- Made with that version's code (git archive of the 0.9.0 server) and sqlite3's iterdump.
BEGIN TRANSACTION;
CREATE TABLE account_settings (
	account_id INTEGER NOT NULL, 
	player TEXT NOT NULL, 
	reader TEXT NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (account_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "account_settings" VALUES(1,'{"speed": 1.3}','{"theme": "sepia"}',1766800000);
CREATE TABLE accounts (
	id INTEGER NOT NULL, 
	abs_user_id VARCHAR(64) NOT NULL, 
	username VARCHAR(128) NOT NULL, 
	abs_type VARCHAR(16) NOT NULL, 
	can_download BOOLEAN NOT NULL, 
	comics BOOLEAN, 
	kindle_email VARCHAR(255), 
	created_at DATETIME NOT NULL, 
	last_login_at DATETIME, 
	PRIMARY KEY (id)
);
INSERT INTO "accounts" VALUES(1,'u-root','Robin','root',1,NULL,NULL,'2026-12-28 02:41:30.272516',NULL);
INSERT INTO "accounts" VALUES(2,'u-kid','kid','user',0,0,NULL,'2026-12-28 02:41:30.272943',NULL);
CREATE TABLE book_descriptions (
	item_id VARCHAR(64) NOT NULL, 
	asked_title VARCHAR(500) NOT NULL, 
	text TEXT, 
	source VARCHAR(40) NOT NULL, 
	checked_at INTEGER NOT NULL, 
	method VARCHAR(20), 
	PRIMARY KEY (item_id)
);
INSERT INTO "book_descriptions" VALUES('item-1','A Book','Words.','openlibrary',1766800000,'ol-audible-1');
CREATE TABLE book_speeds (
	account_id INTEGER NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	speed FLOAT NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (account_id, item_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "book_speeds" VALUES(1,'item-1',1.5,1766800000);
CREATE TABLE collection_rules (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	description TEXT NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	rule TEXT NOT NULL, 
	library_ids TEXT NOT NULL, 
	abs_ids TEXT NOT NULL, 
	created_by VARCHAR(100) NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	last_run INTEGER NOT NULL, 
	last_count INTEGER NOT NULL, 
	last_error TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
INSERT INTO "collection_rules" VALUES(1,'Rama','','series','{"value": "Rama"}','[]','{}','Robin',1766800000,1766800000,0,0,NULL);
CREATE TABLE comic_progress (
	account_id INTEGER NOT NULL, 
	chapter_id INTEGER NOT NULL, 
	series_id INTEGER NOT NULL, 
	series_name VARCHAR(300) NOT NULL, 
	chapter_title VARCHAR(300) NOT NULL, 
	page INTEGER NOT NULL, 
	pages INTEGER NOT NULL, 
	finished BOOLEAN NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (account_id, chapter_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "comic_progress" VALUES(1,7,3,'Saga','',4,20,0,1766800000);
CREATE TABLE connections (
	kind VARCHAR(16) NOT NULL, 
	"key" TEXT NOT NULL, 
	saved_at INTEGER NOT NULL, 
	saved_by VARCHAR(128) NOT NULL, 
	checked_at INTEGER NOT NULL, 
	ok BOOLEAN NOT NULL, 
	detail VARCHAR(300) NOT NULL, 
	PRIMARY KEY (kind)
);
INSERT INTO "connections" VALUES('kavita','kavitaKey12345678',1766800000,'Robin',1766800000,1,'Works.');
CREATE TABLE match_books (
	item_id VARCHAR(64) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	author VARCHAR(200), 
	state VARCHAR(16) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	detail TEXT NOT NULL, 
	updated_at INTEGER NOT NULL, 
	skipped_by VARCHAR(128), 
	PRIMARY KEY (item_id)
);
INSERT INTO "match_books" VALUES('item-2','A Made-up Book',NULL,'look','match','','{}',1766800000,NULL);
CREATE TABLE match_changes (
	id INTEGER NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	"by" VARCHAR(128) NOT NULL, 
	at INTEGER NOT NULL, 
	asin VARCHAR(16), 
	score INTEGER, 
	summary VARCHAR(300) NOT NULL, 
	undo TEXT NOT NULL, 
	undone_at INTEGER, 
	undone_by VARCHAR(128), 
	PRIMARY KEY (id)
);
INSERT INTO "match_changes" VALUES(1,'item-3','Another Book','match','Robin',1766800000,NULL,NULL,'Matched','{}',NULL,NULL);
CREATE TABLE personal_collection_items (
	collection_id INTEGER NOT NULL, 
	source VARCHAR(10) NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	position INTEGER NOT NULL, 
	added_at INTEGER NOT NULL, 
	PRIMARY KEY (collection_id, source, item_id), 
	FOREIGN KEY(collection_id) REFERENCES personal_collections (id) ON DELETE CASCADE
);
INSERT INTO "personal_collection_items" VALUES(1,'abs','item-1',0,1766800000);
CREATE TABLE personal_collections (
	id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	description TEXT NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "personal_collections" VALUES(1,1,'Holiday','',1766800000,1766800000);
CREATE TABLE picture_choices (
	id INTEGER NOT NULL, 
	account_id INTEGER, 
	target VARCHAR(100) NOT NULL, 
	picture_id VARCHAR(32) NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(picture_id) REFERENCES pictures (id) ON DELETE CASCADE
);
INSERT INTO "picture_choices" VALUES(1,1,'book:item-1','pppppppppppppppppppppppppppppppp',1766800000);
CREATE TABLE pictures (
	id VARCHAR(32) NOT NULL, 
	target VARCHAR(100) NOT NULL, 
	file VARCHAR(64) NOT NULL, 
	width INTEGER NOT NULL, 
	height INTEGER NOT NULL, 
	size INTEGER NOT NULL, 
	account_id INTEGER, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL
);
INSERT INTO "pictures" VALUES('pppppppppppppppppppppppppppppppp','book:item-1','ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff',600,900,1234,1,1766800000);
CREATE TABLE play_sessions (
	id VARCHAR(64) NOT NULL, 
	account_id INTEGER NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	converted BOOLEAN NOT NULL, 
	started_at INTEGER NOT NULL, 
	last_saved_at INTEGER NOT NULL, 
	last_place FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE reports (
	id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	note TEXT NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "reports" VALUES(1,2,'item-1','A Book','audio','Skips at 3:00','open',1766800000,1766800000);
CREATE TABLE settings (
	"key" VARCHAR(64) NOT NULL, 
	value TEXT NOT NULL, 
	PRIMARY KEY ("key")
);
INSERT INTO "settings" VALUES('match.on','1');
CREATE TABLE sign_ins (
	id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	device VARCHAR(128), 
	abs_access_token TEXT NOT NULL, 
	abs_refresh_token TEXT NOT NULL, 
	access_expires_at INTEGER NOT NULL, 
	created_at INTEGER NOT NULL, 
	last_used_at INTEGER NOT NULL, 
	last_ip VARCHAR(64), 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "sign_ins" VALUES(1,1,'0000000000000000000000000000000000000000000000000000000000000000','Made-up browser','made-up-access','made-up-refresh',1766803600,1766800000,1766800000,'192.168.1.50');
CREATE TABLE version_choices (
	account_id INTEGER NOT NULL, 
	book_key VARCHAR(300) NOT NULL, 
	item_id VARCHAR(64) NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (account_id, book_key), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
INSERT INTO "version_choices" VALUES(1,'a book|someone','item-1',1766800000);
CREATE UNIQUE INDEX ix_accounts_abs_user_id ON accounts (abs_user_id);
CREATE INDEX ix_match_books_state ON match_books (state);
CREATE INDEX ix_match_books_updated_at ON match_books (updated_at);
CREATE INDEX ix_match_changes_item_id ON match_changes (item_id);
CREATE INDEX ix_match_changes_at ON match_changes (at);
CREATE INDEX ix_sign_ins_account_id ON sign_ins (account_id);
CREATE UNIQUE INDEX ix_sign_ins_token_hash ON sign_ins (token_hash);
CREATE INDEX ix_play_sessions_account_id ON play_sessions (account_id);
CREATE INDEX ix_comic_progress_updated_at ON comic_progress (updated_at);
CREATE INDEX ix_comic_progress_series_id ON comic_progress (series_id);
CREATE INDEX ix_reports_item_id ON reports (item_id);
CREATE INDEX ix_reports_status ON reports (status);
CREATE INDEX ix_reports_account_id ON reports (account_id);
CREATE INDEX ix_personal_collections_account_id ON personal_collections (account_id);
CREATE INDEX ix_pictures_account_id ON pictures (account_id);
CREATE INDEX ix_pictures_target ON pictures (target);
CREATE INDEX ix_picture_choices_account_id ON picture_choices (account_id);
CREATE INDEX ix_picture_choices_target ON picture_choices (target);
COMMIT;
