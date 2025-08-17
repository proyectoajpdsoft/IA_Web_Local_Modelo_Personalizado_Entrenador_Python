import time
import hashlib
import json
import os
from sqlalchemy import create_engine, text

# Importar objetos compartidos desde el paquete de la aplicación
from app import APP_CONFIG, db_import_progress, app

# La ruta al fichero de configuración es relativa al directorio raíz donde se ejecuta ia_web.py
CONFIG_FILE = 'config.json'

def run_db_import(data):
    """
    Se conecta a una base de datos, ejecuta una consulta, y guarda los resultados en ficheros de texto.
    Esta función está diseñada para ser ejecutada en un hilo separado para no bloquear la interfaz.
    """
    global db_import_progress, APP_CONFIG
    try:
        db_type = data.get('db_type')
        query = data.get('query')
        field_name = data.get('field_name')
        connection_url = ""

        if db_type == 'sqlite':
            db_path = data.get('db_path')
            if not db_path:
                raise ValueError("La ruta del fichero SQLite es requerida.")
            connection_url = f"sqlite:///{db_path}"
        else:
            host = data.get('host')
            port = data.get('port')
            user = data.get('user')
            password = data.get('password')
            db_name = data.get('db_name')

            if not all([host, port, user, db_name]):
                raise ValueError("Host, Puerto, Usuario y Base de Datos son requeridos.")
            
            if db_type == 'mysql':
                connection_url = f"mysql+mysqlconnector://{user}:{password}@{host}:{port}/{db_name}"
            elif db_type == 'postgresql':
                connection_url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db_name}"
            elif db_type == 'sqlserver':
                driver = "ODBC Driver 17 for SQL Server".replace(" ", "+")
                connection_url = f"mssql+pyodbc://{user}:{password}@{host}:{port}/{db_name}?driver={driver}"
            elif db_type == 'oracle':
                connection_url = f"oracle+oracledb://{user}:{password}@{host}:{port}/?service_name={db_name}"

        if not connection_url:
            raise ValueError("Tipo de base de datos no soportado.")

        engine = create_engine(connection_url)
        with engine.connect() as connection:
            result = connection.execute(text(query))
            all_rows = result.fetchall()
            
            total_records = len(all_rows)
            db_import_progress["total"] = total_records
            saved_count = 0

            for row in all_rows:
                row_dict = row._mapping
                if field_name not in row_dict:
                    raise ValueError(f"El campo '{field_name}' no se encontró en los resultados.")
                
                text_content = str(row_dict[field_name])
                if text_content and text_content.strip():
                    filename = f"db_import_{hashlib.md5(text_content.encode()).hexdigest()}.txt"
                    filepath = os.path.join(APP_CONFIG['pdf_dir'], filename)
                    with open(filepath, 'w', encoding='utf-8') as f:
                        f.write(text_content)
                    saved_count += 1
                
                db_import_progress["procesados"] += 1
                db_import_progress["saved"] = saved_count
                time.sleep(0.01) # Pequeña pausa para que la UI pueda actualizarse
            
        db_import_progress["mensaje"] = f"{saved_count} de {total_records} registros guardados. Regenera el índice."
        
        # Guardar la configuración de la BD para la próxima vez
        APP_CONFIG['db_connection'] = data
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(APP_CONFIG, f, indent=4)
        
    except Exception as e:
        app.logger.error(f"Error en la importación desde DB: {e}", exc_info=True)
        db_import_progress["mensaje"] = f"Error: {e}"
    finally:
        db_import_progress["en_progreso"] = False