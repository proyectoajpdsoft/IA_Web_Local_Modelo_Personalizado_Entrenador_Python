import os
from watchdog.observers import Observer
from app import app, APP_CONFIG
from app.rag_core import FileChangeHandler

if __name__ == '__main__':
    # Iniciar el observador de ficheros
    observer = Observer()
    handler = FileChangeHandler(app.app_context())
    
    pdf_path = APP_CONFIG['pdf_dir']
    if os.path.exists(pdf_path):
        observer.schedule(handler, pdf_path, recursive=True)
        app.logger.info(f"Observador iniciado en '{pdf_path}'.")

    observer.start()
    
    app.logger.info("-> Servidor web listo en http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)
    
    observer.stop()
    observer.join()