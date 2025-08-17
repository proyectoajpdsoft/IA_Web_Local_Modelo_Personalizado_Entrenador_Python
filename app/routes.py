import threading
import os
import json
from flask import render_template, request, jsonify, make_response, session, redirect, url_for
from markdown import markdown
import ollama

from app import app, APP_CONFIG, progreso_actual, db_import_progress, UNANSWERED_QUESTIONS_FILE
from .auth import admin_required
from .rag_core import get_rag_response, actualizar_indice, guardar_correccion_logica
from .db_importer import run_db_import
from .logging_config import get_logs, purge_logs

@app.route('/')
def index_route():
    try:
        ollama_models_raw = ollama.list().get('models', [])
        ollama_models = [{'nombre': m.get('model'), 'tamano_gb': round(m.get('size', 0) / 1e9, 2), 'parametros': m.get('details', {}).get('parameter_size', 'N/A'), 'familia': m.get('details', {}).get('family', 'N/A')} for m in ollama_models_raw if m.get('model') != APP_CONFIG['model_name']]
    except Exception: ollama_models = []
    modelo_empresa = {'nombre': APP_CONFIG['model_name']}
    return render_template('index.html', empresa_model=modelo_empresa, ollama_models=ollama_models, APP_CONFIG=APP_CONFIG)

@app.route('/login', methods=['POST'])
def login():
    if request.form.get('password') == APP_CONFIG['admin_password']:
        session['is_admin'] = True; return jsonify({"status": "success"})
    return jsonify({"status": "error", "message": "Contraseña incorrecta"}), 401

@app.route('/logout')
def logout():
    session.pop('is_admin', None); return redirect(url_for('index_route'))

@app.route('/config', methods=['GET', 'POST'])
@admin_required
def manage_config():
    global APP_CONFIG
    if request.method == 'POST':
        new_config_data = request.get_json()
        current_config = APP_CONFIG.copy(); current_config.update(new_config_data)
        with open('config.json', 'w', encoding='utf-8') as f: json.dump(current_config, f, indent=4)
        APP_CONFIG = current_config
        return jsonify({"status": "success", "message": "Configuración guardada. Reinicia la aplicación."})
    return jsonify(APP_CONFIG)

@app.route('/chat', methods=['POST'])
def chat():
    data = request.json; modelo, mensaje = data.get('modelo'), data.get('mensaje', '').strip()
    if not modelo or not mensaje: return jsonify({"error": "Faltan datos."}), 400
    try:
        respuesta_raw = get_rag_response(mensaje) if modelo == APP_CONFIG['model_name'] else ollama.chat(model=modelo, messages=[{'role': 'user', 'content': mensaje}])['message']['content']
        return jsonify({"respuesta": markdown(respuesta_raw, extensions=['fenced_code', 'codehilite']), "respuesta_raw": respuesta_raw})
    except Exception as e: return jsonify({"error": f"Error: {e}"}), 500

@app.route('/guardar_correccion', methods=['POST'])
@admin_required
def guardar_correccion_route():
    try:
        return guardar_correccion_logica(request.get_json())
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/progreso')
def obtener_progreso():
    return jsonify(progreso_actual)

@app.route('/seleccionar_modelo', methods=['POST'])
def seleccionar_modelo():
    resp = make_response(jsonify({"status": "success", "modelo": request.form['modelo']}))
    resp.set_cookie('modelo_seleccionado', request.form['modelo'])
    return resp

@app.route('/regenerate_index', methods=['POST'])
@admin_required
def regenerate_index():
    if progreso_actual.get("en_progreso"): return jsonify({"status": "error", "message": "La regeneración ya está en progreso."}), 409
    app.logger.info("Solicitud manual para regenerar el índice recibida.")
    threading.Thread(target=actualizar_indice).start()
    return jsonify({"status": "success", "message": "Proceso de regeneración iniciado."})

@app.route('/import_from_db', methods=['POST'])
@admin_required
def import_from_db():
    global db_import_progress
    if db_import_progress.get("en_progreso"): return jsonify({"status": "error", "message": "Otra importación ya está en progreso."}), 409
    data = request.get_json()
    db_import_progress = {"en_progreso": True, "procesados": 0, "total": 0, "saved": 0, "mensaje": ""}
    threading.Thread(target=run_db_import, args=(data,)).start()
    return jsonify({"status": "success", "message": "Proceso de importación iniciado."})

@app.route('/import_progress')
@admin_required
def import_progress():
    return jsonify(db_import_progress)

@app.route('/logs')
@admin_required
def logs_route():
    # Simplificado: ahora devolvemos todos los logs para que la biblioteca JS los maneje
    logs, _ = get_logs(page=1, per_page=10000) # Devolver un número grande de logs
    return jsonify({'data': logs}) # La biblioteca espera los datos en una clave "data"

@app.route('/purge_logs', methods=['POST'])
@admin_required
def purge_logs_route():
    try:
        days = request.json.get('days')
        message = purge_logs(days_old=int(days)) if days is not None else purge_logs()
        return jsonify({"status": "success", "message": message})
    except Exception as e:
        app.logger.error(f"Error al purgar logs: {e}", exc_info=True)
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/unanswered_questions')
@admin_required
def get_unanswered_questions():
    if not os.path.exists(UNANSWERED_QUESTIONS_FILE): return jsonify({})
    try:
        with open(UNANSWERED_QUESTIONS_FILE, 'r', encoding='utf-8') as f: questions_data = json.load(f)
        show_all = request.args.get('show_all', 'false').lower() == 'true'
        if show_all: return jsonify(questions_data)
        else: return jsonify({q: s for q, s in questions_data.items() if s == 'pending'})
    except: return jsonify({})