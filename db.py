"""PostgreSQL-адаптер. psycopg импортируется только при реальном соединении."""
import os

def connection():
    import psycopg
    return psycopg.connect(host=os.getenv("PGHOST","db"), dbname=os.getenv("PGDATABASE","canary"),
                           user=os.getenv("PGUSER","canary"), password=os.environ["PGPASSWORD"],
                           connect_timeout=4)

class Store:
    def create_attempt(self, ident, mode):
        with connection() as db:
            db.execute("INSERT INTO canary_attempts (id,mode) VALUES (%s,%s)", (ident,mode))

    def valid_attempt(self, ident, mode):
        with connection() as db:
            return db.execute("""SELECT 1 FROM canary_attempts WHERE id=%s AND mode=%s
                AND created_at > now()-interval '10 minutes'""",(ident,mode)).fetchone() is not None

    def insert_test(self, ident, mode):
        with connection() as db:
            result=db.execute("""INSERT INTO canary_leads (id,mode)
              SELECT id,mode FROM canary_attempts WHERE id=%s AND mode=%s
              AND created_at > now()-interval '10 minutes'
              ON CONFLICT (id) DO NOTHING RETURNING id""",(ident,mode)).fetchone()
            return result is not None

    def update_smtp(self, ident, code):
        with connection() as db:
            db.execute("UPDATE canary_leads SET smtp_code=%s,status=%s WHERE id=%s AND smtp_code IS NULL",
                       (code,"accepted" if code==250 else "smtp_failed",ident))

    def get_test(self, ident):
        with connection() as db:
            row=db.execute("SELECT mode,smtp_code,status FROM canary_leads WHERE id=%s",(ident,)).fetchone()
            return dict(mode=row[0],smtp_code=row[1],status=row[2]) if row else None

    def insert_real(self, name, phone):
        with connection() as db:
            db.execute("INSERT INTO demo_real_leads (name,phone) VALUES (%s,%s)",(name,phone))

    def record_callback(self, ident, mode, code):
        with connection() as db:
            row=db.execute("""INSERT INTO canary_leads (id,mode,smtp_code,status)
                SELECT id,mode,%s,%s FROM canary_attempts
                WHERE id=%s AND mode=%s AND created_at > now()-interval '10 minutes'
                ON CONFLICT (id) DO UPDATE SET smtp_code=EXCLUDED.smtp_code,status=EXCLUDED.status
                WHERE canary_leads.smtp_code IS NULL OR canary_leads.smtp_code=EXCLUDED.smtp_code
                RETURNING id""",(code,"accepted" if code==250 else "smtp_failed",ident,mode)).fetchone()
            return row is not None
