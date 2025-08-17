import os
import time
import json
import hashlib
import subprocess
import threading
from watchdog.events import FileSystemEventHandler

from llama_index.llms.ollama import Ollama 
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex, StorageContext, load_index_from_storage, PromptTemplate
from llama_index.core.embeddings import resolve_embed_model
from flask import jsonify

import ollama
from app import APP_CONFIG, progreso_actual, app, UNANSWERED_QUESTIONS_FILE

RAG_PROMPT_TEMPLATE = """
Usa la siguiente información de contexto para responder a la pregunta del usuario.
Tu directiva es responder ÚNICAMENTE basándote en este contexto.
Si la respuesta no se encuentra en el texto, responde exactamente: 'No tengo esa información en mis documentos.' No inventes nada.

Contexto:
{context_str}

Pregunta del usuario:
{query_str}

Respuesta:
"""

class FileChangeHandler(FileSystemEventHandler):
    def __init__(self, app_context):
        self.app_context = app_context
    def on_modified(self, event):
        if not event.is_directory and (event.src_path.endswith(('.pdf', '.txt'))):
            with self.app_context:
                app.logger.info(f"Detectado cambio en '{event.src_path}', actualizando índice...")
                threading.Thread(target=actualizar_indice).start()

def verificar_modelo_ollama(nombre_modelo):
    try:
        modelos_locales = ollama.list().get('models', [])
        return any(m['name'].startswith(nombre_modelo) for m in modelos_locales)
    except Exception:
        return False

def crear_modelo_ollama():
    try:
        model_name, modelfile_content = APP_CONFIG['model_name'], APP_CONFIG['modelfile_content']
        with open("Modelfile", "w", encoding="utf-8") as f: f.write(modelfile_content)
        subprocess.run(["ollama", "create", model_name, "-f", "Modelfile"], capture_output=True, text=True, check=True)
        return True
    except Exception as e:
        app.logger.error(f"Error al crear el modelo: {e}", exc_info=True)
        return False

def inicializar_sistema():
    app.logger.info("\nInicializando sistema desde la configuración...")
    if not verificar_modelo_ollama(APP_CONFIG['base_model']):
        try:
            app.logger.warning(f"El modelo base '{APP_CONFIG['base_model']}' no se encuentra. Intentando descargar...")
            ollama.pull(APP_CONFIG['base_model'])
        except Exception as e:
            app.logger.error(f"No se pudo descargar el modelo base: {e}")
            
    crear_modelo_ollama()
    
    if os.listdir(APP_CONFIG['pdf_dir']) or os.listdir(APP_CONFIG['corrections_dir']):
        actualizar_indice()
    return True

def actualizar_indice():
    global progreso_actual
    if progreso_actual.get("en_progreso"): return
    try:
        progreso_actual = {"en_progreso": True, "inicio": time.time(), "procesados": 0, "total": 0}
        all_docs = []
        for dir_path in [APP_CONFIG['pdf_dir'], APP_CONFIG['corrections_dir']]:
            if os.path.exists(dir_path) and os.listdir(dir_path):
                reader = SimpleDirectoryReader(input_dir=dir_path, required_exts=[".pdf", ".txt"])
                all_docs.extend(reader.load_data())
        if not all_docs:
            progreso_actual["en_progreso"] = False
            return
        progreso_actual["total"] = len(all_docs)
        for i, _ in enumerate(all_docs): time.sleep(0.02); progreso_actual["procesados"] = i + 1
        embed_model = resolve_embed_model(f"local:{APP_CONFIG['embed_model']}")
        persist_path = os.path.join(APP_CONFIG['persist_dir'], APP_CONFIG['model_name'])
        index = VectorStoreIndex.from_documents(all_docs, embed_model=embed_model)
        index.storage_context.persist(persist_dir=persist_path)
    finally:
        progreso_actual["en_progreso"] = False

def get_rag_response(prompt):
    persist_path = os.path.join(APP_CONFIG['persist_dir'], APP_CONFIG['model_name'])
    if not os.path.exists(persist_path) or not os.listdir(persist_path):
        return "La base de conocimiento está vacía. Añade documentos o pulsa 'Regenerar'."
    
    embed_model = resolve_embed_model(f"local:{APP_CONFIG['embed_model']}")
    storage_context = StorageContext.from_defaults(persist_dir=persist_path)
    index = load_index_from_storage(storage_context, embed_model=embed_model)
    query_engine = index.as_query_engine(llm=Ollama(model=APP_CONFIG['model_name'], request_timeout=300.0), text_qa_template=PromptTemplate(RAG_PROMPT_TEMPLATE))
    response = str(query_engine.query(prompt))

    no_info_string = "No tengo esa información en mis documentos."
    if response.strip() == no_info_string:
        try:
            questions_data = {}
            if os.path.exists(UNANSWERED_QUESTIONS_FILE) and os.path.getsize(UNANSWERED_QUESTIONS_FILE) > 0:
                with open(UNANSWERED_QUESTIONS_FILE, 'r', encoding='utf-8') as f:
                    loaded_data = json.load(f)
                    if isinstance(loaded_data, list): questions_data = {q: "completed" for q in loaded_data}
                    else: questions_data = loaded_data
            if prompt not in questions_data:
                questions_data[prompt] = "pending"
                with open(UNANSWERED_QUESTIONS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(questions_data, f, indent=4)
        except Exception as e:
            app.logger.error(f"No se pudo guardar la pregunta sin respuesta: {e}", exc_info=True)
            
    return response

def guardar_correccion_logica(data):
    pregunta, respuesta_correcta = data.get('pregunta'), data.get('respuesta_correcta')
    if not pregunta or not respuesta_correcta:
        return jsonify({"status": "error", "message": "Faltan datos."}), 400
    
    filename = hashlib.md5(pregunta.encode()).hexdigest() + ".txt"
    with open(os.path.join(APP_CONFIG['corrections_dir'], filename), 'w', encoding='utf-8') as f:
        f.write(f"PREGUNTA: {pregunta}\nRESPUESTA CORRECTA: {respuesta_correcta}")
    
    try:
        questions = {}
        if os.path.exists(UNANSWERED_QUESTIONS_FILE) and os.path.getsize(UNANSWERED_QUESTIONS_FILE) > 0:
            with open(UNANSWERED_QUESTIONS_FILE, 'r', encoding='utf-8') as f:
                loaded_data = json.load(f)
                if isinstance(loaded_data, list): questions = {q: "completed" for q in loaded_data}
                else: questions = loaded_data
        
        questions[pregunta] = "completed"
        with open(UNANSWERED_QUESTIONS_FILE, 'w', encoding='utf-8') as f:
            json.dump(questions, f, indent=4)

    except Exception as e:
        app.logger.error(f"No se pudo actualizar el estado de la pregunta: {e}")

    return jsonify({"status": "success", "message": "Corrección guardada."})