import sqlite3
import logging
from datetime import datetime
from config.config import DB_FILE

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.connection = None
        self.init_db()

    def init_db(self):
        try:
            self.connection = sqlite3.connect(self.db_file, check_same_thread=False)
            cursor = self.connection.cursor()

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT NOT NULL,
                chat_id INTEGER NOT NULL,
                chat_title TEXT NOT NULL,
                request_date TIMESTAMP NOT NULL,
                status TEXT NOT NULL,
                approved_by INTEGER,
                approved_date TIMESTAMP
            )
            ''')

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY,
                key TEXT UNIQUE NOT NULL,
                value TEXT,
                updated_at TIMESTAMP NOT NULL,
                updated_by INTEGER
            )
            ''')

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS scheduled_broadcasts (
                id INTEGER PRIMARY KEY,
                text TEXT NOT NULL,
                entities TEXT,
                photo_path TEXT,
                scheduled_at TIMESTAMP NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                video_path TEXT
            )
            ''')

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS broadcast_templates (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                text TEXT NOT NULL,
                entities TEXT,
                photo_path TEXT,
                buttons TEXT,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL,
                video_path TEXT
            )
            ''')

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS auto_send_rules (
                id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                template_id INTEGER NOT NULL,
                delay_seconds INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL,
                FOREIGN KEY (template_id) REFERENCES broadcast_templates(id)
            )
            ''')

            cursor.execute('''
            CREATE TABLE IF NOT EXISTS broadcast_users (
                user_id INTEGER PRIMARY KEY,
                fail_count INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                deactivated_at TIMESTAMP
            )
            ''')

            self._migrate(cursor)
            self.connection.commit()
        except sqlite3.Error as e:
            logger.error(f"DB init error: {e}")

    def _migrate(self, cursor):
        migrations = [
            ("scheduled_broadcasts", "video_path", "TEXT"),
            ("broadcast_templates", "video_path", "TEXT"),
            ("broadcast_users", "fail_count", "INTEGER NOT NULL DEFAULT 0"),
            ("broadcast_users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
            ("broadcast_users", "deactivated_at", "TEXT"),
        ]
        for table, column, col_type in migrations:
            try:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
            except sqlite3.OperationalError:
                pass

    def add_broadcast_template(self, name, text, entities, photo_path, buttons, created_by, video_path=None):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            INSERT INTO broadcast_templates
                (name, text, entities, photo_path, buttons, created_by, created_at, video_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (name, text, entities, photo_path, buttons, created_by,
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"), video_path))
            self.connection.commit()
            return cursor.lastrowid
        except sqlite3.Error as e:
            logger.error(f"add_broadcast_template error: {e}")
            return None

    def get_all_templates(self):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT * FROM broadcast_templates ORDER BY created_at DESC')
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_all_templates error: {e}")
            return []

    def get_template_by_id(self, template_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT * FROM broadcast_templates WHERE id = ?', (template_id,))
            return cursor.fetchone()
        except sqlite3.Error as e:
            logger.error(f"get_template_by_id error: {e}")
            return None

    def delete_template(self, template_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('DELETE FROM broadcast_templates WHERE id = ?', (template_id,))
            cursor.execute('DELETE FROM auto_send_rules WHERE template_id = ?', (template_id,))
            self.connection.commit()
            return True
        except sqlite3.Error as e:
            logger.error(f"delete_template error: {e}")
            return False

    def add_auto_send_rule(self, chat_id, template_id, delay_seconds, created_by):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            INSERT INTO auto_send_rules (chat_id, template_id, delay_seconds, is_active, created_by, created_at)
            VALUES (?, ?, ?, 1, ?, ?)
            ''', (chat_id, template_id, delay_seconds, created_by,
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            self.connection.commit()
            return cursor.lastrowid
        except sqlite3.Error as e:
            logger.error(f"add_auto_send_rule error: {e}")
            return None

    def get_auto_send_rules(self, chat_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            SELECT r.*, t.name, t.text, t.entities, t.photo_path, t.buttons, t.video_path
            FROM auto_send_rules r
            JOIN broadcast_templates t ON r.template_id = t.id
            WHERE r.chat_id = ? AND r.is_active = 1
            ORDER BY r.delay_seconds ASC
            ''', (chat_id,))
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_auto_send_rules error: {e}")
            return []

    def get_all_auto_send_rules(self):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            SELECT r.*, t.name, t.text, t.entities, t.photo_path, t.buttons, t.video_path
            FROM auto_send_rules r
            JOIN broadcast_templates t ON r.template_id = t.id
            ORDER BY r.chat_id, r.delay_seconds ASC
            ''')
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_all_auto_send_rules error: {e}")
            return []

    def delete_auto_send_rule(self, rule_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('DELETE FROM auto_send_rules WHERE id = ?', (rule_id,))
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"delete_auto_send_rule error: {e}")
            return False

    def toggle_auto_send_rule(self, rule_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            UPDATE auto_send_rules SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END
            WHERE id = ?
            ''', (rule_id,))
            self.connection.commit()
            cursor.execute('SELECT is_active FROM auto_send_rules WHERE id = ?', (rule_id,))
            row = cursor.fetchone()
            return row[0] if row else None
        except sqlite3.Error as e:
            logger.error(f"toggle_auto_send_rule error: {e}")
            return None

    def add_scheduled_broadcast(self, text, entities, photo_path, scheduled_at, created_by, video_path=None):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            INSERT INTO scheduled_broadcasts
                (text, entities, photo_path, scheduled_at, created_by, created_at, status, video_path)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
            ''', (text, entities, photo_path,
                  scheduled_at.strftime("%Y-%m-%d %H:%M:%S"),
                  created_by,
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                  video_path))
            self.connection.commit()
            return cursor.lastrowid
        except sqlite3.Error as e:
            logger.error(f"add_scheduled_broadcast error: {e}")
            return None

    def get_pending_scheduled_broadcasts(self):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            SELECT * FROM scheduled_broadcasts WHERE status = 'pending' ORDER BY scheduled_at ASC
            ''')
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_pending_scheduled_broadcasts error: {e}")
            return []

    def get_due_scheduled_broadcasts(self):
        try:
            cursor = self.connection.cursor()
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute('''
            SELECT * FROM scheduled_broadcasts
            WHERE status = 'pending' AND scheduled_at <= ?
            ORDER BY scheduled_at ASC
            ''', (now,))
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_due_scheduled_broadcasts error: {e}")
            return []

    def mark_scheduled_broadcast_sent(self, broadcast_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute("UPDATE scheduled_broadcasts SET status = 'sent' WHERE id = ?", (broadcast_id,))
            self.connection.commit()
            return True
        except sqlite3.Error as e:
            logger.error(f"mark_scheduled_broadcast_sent error: {e}")
            return False

    def cancel_scheduled_broadcast(self, broadcast_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            UPDATE scheduled_broadcasts SET status = 'cancelled'
            WHERE id = ? AND status = 'pending'
            ''', (broadcast_id,))
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"cancel_scheduled_broadcast error: {e}")
            return False

    def get_scheduled_broadcast_by_id(self, broadcast_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT * FROM scheduled_broadcasts WHERE id = ?', (broadcast_id,))
            return cursor.fetchone()
        except sqlite3.Error as e:
            logger.error(f"get_scheduled_broadcast_by_id error: {e}")
            return None

    def add_request(self, user_id, username, full_name, chat_id, chat_title):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            INSERT INTO requests
            (user_id, username, full_name, chat_id, chat_title, request_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (user_id, username, full_name, chat_id, chat_title,
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "pending"))
            self.connection.commit()
            return cursor.lastrowid
        except sqlite3.Error as e:
            logger.error(f"add_request error: {e}")
            return None

    def get_pending_requests(self, chat_id=None):
        try:
            cursor = self.connection.cursor()
            if chat_id is not None:
                cursor.execute(
                    "SELECT * FROM requests WHERE status = 'pending' AND chat_id = ? ORDER BY request_date DESC",
                    (chat_id,))
            else:
                cursor.execute("SELECT * FROM requests WHERE status = 'pending' ORDER BY request_date DESC")
            return cursor.fetchall()
        except sqlite3.Error as e:
            logger.error(f"get_pending_requests error: {e}")
            return []

    def approve_request(self, request_id, admin_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            UPDATE requests SET status = 'approved', approved_by = ?, approved_date = ?
            WHERE id = ? AND status = 'pending'
            ''', (admin_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), request_id))
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"approve_request error: {e}")
            return False

    def reject_request(self, request_id, admin_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            UPDATE requests SET status = 'rejected', approved_by = ?, approved_date = ?
            WHERE id = ? AND status = 'pending'
            ''', (admin_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), request_id))
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"reject_request error: {e}")
            return False

    def auto_approve_request(self, user_id, chat_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            UPDATE requests SET status = 'auto_approved', approved_date = ?
            WHERE user_id = ? AND chat_id = ? AND status = 'pending'
            ''', (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id, chat_id))
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"auto_approve_request error: {e}")
            return False

    def get_user_request(self, user_id, chat_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            SELECT * FROM requests
            WHERE user_id = ? AND chat_id = ? AND status = 'pending'
            ORDER BY request_date DESC LIMIT 1
            ''', (user_id, chat_id))
            return cursor.fetchone()
        except sqlite3.Error as e:
            logger.error(f"get_user_request error: {e}")
            return None

    def get_request_by_id(self, request_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT * FROM requests WHERE id = ?', (request_id,))
            return cursor.fetchone()
        except sqlite3.Error as e:
            logger.error(f"get_request_by_id error: {e}")
            return None

    def set_setting(self, key, value, admin_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
            INSERT OR REPLACE INTO settings (key, value, updated_at, updated_by)
            VALUES (?, ?, ?, ?)
            ''', (key, value, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), admin_id))
            self.connection.commit()
            return True
        except sqlite3.Error as e:
            logger.error(f"set_setting error: {e}")
            return False

    def get_setting(self, key, default=None):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT value FROM settings WHERE key = ?', (key,))
            result = cursor.fetchone()
            return result[0] if result else default
        except sqlite3.Error as e:
            logger.error(f"get_setting error: {e}")
            return default

    def delete_setting(self, key, admin_id):
        try:
            cursor = self.connection.cursor()
            cursor.execute('DELETE FROM settings WHERE key = ?', (key,))
            self.connection.commit()
            return True
        except sqlite3.Error as e:
            logger.error(f"delete_setting error: {e}")
            return False

    def get_unique_user_ids(self):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
                SELECT DISTINCT r.user_id
                FROM requests r
                WHERE r.user_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM broadcast_users bu
                      WHERE bu.user_id = r.user_id AND bu.is_active = 0
                  )
            ''')
            return [row[0] for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f"get_unique_user_ids error: {e}")
            return []

    def get_all_unique_user_ids(self):
        try:
            cursor = self.connection.cursor()
            cursor.execute('SELECT DISTINCT user_id FROM requests WHERE user_id IS NOT NULL')
            return [row[0] for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f"get_all_unique_user_ids error: {e}")
            return []

    def record_broadcast_success(self, user_id: int):
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
                INSERT INTO broadcast_users (user_id, fail_count, is_active)
                VALUES (?, 0, 1)
                ON CONFLICT(user_id) DO UPDATE SET fail_count = 0
            ''', (user_id,))
            self.connection.commit()
        except sqlite3.Error as e:
            logger.error(f"record_broadcast_success error: {e}")

    def record_broadcast_fail(self, user_id: int, max_fails: int = 3) -> bool:
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
                INSERT INTO broadcast_users (user_id, fail_count, is_active)
                VALUES (?, 1, 1)
                ON CONFLICT(user_id) DO UPDATE SET fail_count = fail_count + 1
            ''', (user_id,))
            self.connection.commit()

            cursor.execute('SELECT fail_count, is_active FROM broadcast_users WHERE user_id = ?', (user_id,))
            row = cursor.fetchone()
            if row and row[0] >= max_fails and row[1] == 1:
                cursor.execute('''
                    UPDATE broadcast_users SET is_active = 0, deactivated_at = ?
                    WHERE user_id = ?
                ''', (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))
                self.connection.commit()
                return True
            return False
        except sqlite3.Error as e:
            logger.error(f"record_broadcast_fail error: {e}")
            return False

    def get_broadcast_user_stats(self) -> dict:
        try:
            cursor = self.connection.cursor()
            cursor.execute('''
                SELECT
                    COUNT(DISTINCT r.user_id) as total,
                    COUNT(DISTINCT CASE WHEN bu.is_active = 0 THEN r.user_id END) as deactivated
                FROM requests r
                LEFT JOIN broadcast_users bu ON bu.user_id = r.user_id
            ''')
            row = cursor.fetchone()
            return {"total": row[0], "deactivated": row[1]} if row else {"total": 0, "deactivated": 0}
        except sqlite3.Error as e:
            logger.error(f"get_broadcast_user_stats error: {e}")
            return {"total": 0, "deactivated": 0}

    def close(self):
        if self.connection:
            self.connection.close()

    def __del__(self):
        self.close()