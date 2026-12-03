import os
import threading
import hashlib
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import cgi
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
from telegram import InputFile
import io

# ID DE TU BÓVEDA - Donde va a caer todo
VAULT_ID = -1004291723463

# CLAVE SECRETA PARA EL ATAJO - Cambiala por una que solo tu sepas
# Esta misma clave la pondremos en el Atajo despues
SYNC_SECRET = os.getenv("SYNC_SECRET", "sync_8412_clave_cambiar")

# Archivo para no repetir fotos
SEEN_FILE = "seen_sync.json"

def cargar_vistos():
    try:
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    except:
        return set()

def guardar_visto(hash_val):
    vistos = cargar_vistos()
    vistos.add(hash_val)
    try:
        with open(SEEN_FILE, "w") as f:
            json.dump(list(vistos), f)
    except:
        pass

# --- Guardamos la app de Telegram para usarla desde el servidor web ---
telegram_app = None

class SyncHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot activo - Sync listo")

    def do_POST(self):
        # Solo aceptamos /upload_sync
        parsed = urlparse(self.path)
        if parsed.path != "/upload_sync":
            self.send_response(404)
            self.end_headers()
            return

        # Verificar clave
        qs = parse_qs(parsed.query)
        secret = qs.get("secret", [""])[0]
        if secret != SYNC_SECRET:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"Forbidden")
            return

        # Leer el archivo que manda el Atajo
        content_type = self.headers.get('Content-Type', '')
        if 'multipart' not in content_type:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Need multipart")
            return

        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': content_type}
        )

        if 'file' not in form:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"No file")
            return

        file_item = form['file']
        filename = file_item.filename or "foto.jpg"
        file_data = file_item.file.read()

        # Deduplicar por nombre + tamano + hash
        hash_val = hashlib.md5(f"{filename}_{len(file_data)}_{hashlib.md5(file_data).hexdigest()}".encode()).hexdigest()
        vistos = cargar_vistos()
        if hash_val in vistos:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"DUPLICATE")
            print(f"Duplicado ignorado: {filename}")
            return

        # Mandar a la boveda usando el bot
        try:
            import asyncio
            # Usamos el bot de telegram_app
            async def enviar():
                bio = io.BytesIO(file_data)
                bio.name = filename
                # Si es video, mandarlo como video, si no como foto/documento
                if filename.lower().endswith(('.mp4', '.mov', '.mkv')):
                    await telegram_app.bot.send_video(chat_id=VAULT_ID, video=bio, caption=f"Sync 8412 - {filename}", supports_streaming=True)
                else:
                    await telegram_app.bot.send_document(chat_id=VAULT_ID, document=bio, filename=filename, caption=f"Sync 8412 - {filename}")

            # Correr en el loop del bot
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(enviar())
            loop.close()

            guardar_visto(hash_val)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
            print(f"Sync OK: {filename}")
        except Exception as e:
            print(f"Error sync: {e}")
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Error")

    def log_message(self, format, *args):
        return

def run_web_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), SyncHandler)
    server.serve_forever()

threading.Thread(target=run_web_server, daemon=True).start()
# --- FIN DEL SERVIDOR ---

async def respaldo_automatico(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.channel_post or update.message
    if not msg:
        return
    origen_id = update.effective_chat.id
    # No respaldar lo que ya esta en la boveda
    if origen_id == VAULT_ID:
        return
    try:
        await context.bot.copy_message(
            chat_id=VAULT_ID,
            from_chat_id=origen_id,
            message_id=msg.message_id
        )
        print(f"Respaldo OK desde {origen_id}")
    except Exception as e:
        print(f"Error: {e}")

def main():
    global telegram_app
    token = os.getenv("BOT_TOKEN")
    if not token:
        print("Falta BOT_TOKEN en Environment")
        return
    app = Application.builder().token(token).build()
    telegram_app = app
    app.add_handler(MessageHandler(filters.ALL, respaldo_automatico))
    print("Bot iniciado... esperando archivos")
    app.run_polling()

if __name__ == "__main__":
    main()
