import logging
import sqlite3
from datetime import datetime, timedelta

LOG_DATABASE_FILE = 'app.db'

def setup_database():
    """Crea la tabla de logs si no existe."""
    conn = sqlite3.connect(LOG_DATABASE_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME NOT NULL,
            level TEXT NOT NULL,
            message TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

class SQLiteHandler(logging.Handler):
    """Un manejador de logging que escribe los registros en una base de datos SQLite."""
    def __init__(self):
        super().__init__()
        setup_database()

    def emit(self, record):
        try:
            conn = sqlite3.connect(LOG_DATABASE_FILE)
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO logs (timestamp, level, message) VALUES (?, ?, ?)",
                (datetime.now(), record.levelname, self.format(record))
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Error al escribir en la base de datos de logs: {e}")

def get_logs(page=1, per_page=25, level='', search_term='', start_date=None, end_date=None):
    """Obtiene logs de la base de datos con filtros y paginación."""
    conn = sqlite3.connect(LOG_DATABASE_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    query = "SELECT * FROM logs WHERE 1=1"
    params = []
    
    if level:
        query += " AND level = ?"
        params.append(level.upper())
    if search_term:
        query += " AND message LIKE ?"
        params.append(f"%{search_term}%")
    if start_date:
        query += " AND timestamp >= ?"
        params.append(start_date)
    if end_date:
        query += " AND timestamp <= ?"
        params.append(end_date)
        
    count_query = query.replace("SELECT *", "SELECT COUNT(*)")
    total_logs = cursor.execute(count_query, params).fetchone()[0]
    
    query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([per_page, (page - 1) * per_page])
    
    logs = cursor.execute(query, params).fetchall()
    conn.close()
    
    return [dict(log) for log in logs], total_logs

def purge_logs(days_old=None):
    """Elimina logs. Si days_old no es None, elimina los más antiguos que esa fecha."""
    conn = sqlite3.connect(LOG_DATABASE_FILE)
    cursor = conn.cursor()
    if days_old is not None:
        cutoff_date = datetime.now() - timedelta(days=days_old)
        cursor.execute("DELETE FROM logs WHERE timestamp < ?", (cutoff_date,))
        message = f"Logs anteriores a {days_old} días eliminados."
    else:
        cursor.execute("DELETE FROM logs")
        message = "Todos los logs han sido eliminados."
    
    conn.commit()
    conn.close()
    return message