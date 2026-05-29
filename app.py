import os
import subprocess
import tempfile
from flask import Flask, request, jsonify, send_file

app = Flask(__name__)
API_KEY = os.environ.get("API_KEY", "change-me")

@app.route("/health")
def health():
    return {"ok": True}

@app.route("/convert", methods=["POST"])
def convert():
    if request.headers.get("X-API-Key") != API_KEY:
        return jsonify({"error": "unauthorized"}), 401

    data = request.json or {}
    url = data.get("url")
    email = data.get("email", "")
    passcode = data.get("passcode")

    if not url:
        return jsonify({"error": "missing url"}), 400

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        out_path = f.name

    cmd = ["docsend-to-pdf", url, "-o", out_path]
    if email:
        cmd += ["--email", email]
    if passcode:
        cmd += ["--passcode", passcode]

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=240, text=True)
        if result.returncode != 0:
            return jsonify({"error": "conversion failed", "detail": result.stderr}), 500
        return send_file(out_path, mimetype="application/pdf",
                         as_attachment=True, download_name="deck.pdf")
    except subprocess.TimeoutExpired:
        return jsonify({"error": "timeout"}), 504