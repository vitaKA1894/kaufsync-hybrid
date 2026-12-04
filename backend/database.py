import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

# Use DATA_DIR if set, otherwise default to current directory
DATA_DIR = os.getenv("DATA_DIR", ".")
# SQLite Datenbank-Datei
db_path = os.path.join(DATA_DIR, "kaufsync.db")
SQLALCHEMY_DATABASE_URL = f"sqlite:///{db_path}"

# Engine erstellen (check_same_thread ist nur für SQLite nötig; großzügiger Pool + Timeout gegen Locks)
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 15},
    pool_size=20,
    max_overflow=40,
    pool_timeout=10,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=15000;")
        cursor.execute("PRAGMA temp_store=MEMORY;")
    finally:
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Hilfsfunktion, um die Datenbank-Session in FastAPI-Endpunkten abzurufen
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()