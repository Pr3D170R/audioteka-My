CREATE TABLE IF NOT EXISTS books (id TEXT PRIMARY KEY,title TEXT UNIQUE NOT NULL,author TEXT NOT NULL);
INSERT OR IGNORE INTO books VALUES('king','Аватар Короля','Худье Лань');
CREATE TABLE IF NOT EXISTS tracks (id TEXT PRIMARY KEY,book TEXT REFERENCES books(id),num INTEGER,title TEXT,duration INTEGER,size INTEGER, UNIQUE(book,num));
CREATE TABLE IF NOT EXISTS audio_parts (track TEXT REFERENCES tracks(id),part INTEGER,bytes BLOB,PRIMARY KEY(track,part));
CREATE TABLE IF NOT EXISTS reading (reader TEXT REFERENCES readers(id) ON DELETE CASCADE,book TEXT REFERENCES books(id),progress TEXT,revision INTEGER,PRIMARY KEY(reader,book));
