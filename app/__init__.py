import os
import json
import logging
import sys
from flask import Flask

# Importar la nueva configuración de logging
from .logging_config import SQLiteHandler

CONFIG_FILE = 'config.json'
UNANSWERED_QUESTIONS_FILE = 'preguntas_sin_respuesta.json'
APP_CONFIG = {}

def load_config():
    global APP_CONFIG
    if not os.path.exists(CONFIG_FILE):
        default_config = {
            "admin_password": "admin","model_name": "ia-proyectoa","base_model": "llama3",
            "pdf_dir": "pdfs","corrections_dir": "correcciones","persist_dir": "indices",
            "embed_model": "BAAI/bge-small-en-v1.5",
            "modelfile_content": f"FROM llama3\nSYSTEM \"\"\"Eres un asistente QA.\"\"\"",
            "db_connection": {}
        }
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f: json.dump(default_config, f, indent=4)
        APP_CONFIG = default_config
    else:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f: APP_CONFIG = json.load(f)
        if 'db_connection' not in APP_CONFIG: APP_CONFIG['db_connection'] = {}
            
    os.makedirs(APP_CONFIG['pdf_dir'], exist_ok=True)
    os.makedirs(APP_CONFIG['corrections_dir'], exist_ok=True)
    os.makedirs(os.path.join(APP_CONFIG['persist_dir'], APP_CONFIG['model_name']), exist_ok=True)

# Configuración de logging para usar la base de datos
logging.basicConfig(
    level=logging.INFO,
    format='%(message)s',
    handlers=[
        SQLiteHandler(),
        logging.StreamHandler(sys.stdout)
    ]
)

load_config()

app = Flask(__name__, template_folder='../templates', static_folder='../static')
app.secret_key = os.urandom(24)

progreso_actual = {"en_progreso": False}
db_import_progress = {"en_progreso": False}

# Importar las rutas y el núcleo de la lógica DESPUÉS de inicializar la app
from app import routes
from app.rag_core import inicializar_sistema
import ollama

try:
    ollama.list()
    if not inicializar_sistema():
        app.logger.error("La inicialización del sistema falló. Saliendo.")
        sys.exit(1)
except Exception as e:
    app.logger.error(f"No se pudo conectar con Ollama. Asegúrate de que está en ejecución. Error: {e}")
    sys.exit(1)