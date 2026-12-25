from flask import Flask, jsonify, request
import os
from copy import deepcopy

app = Flask(__name__)
app.config["ENABLE_LAB_RESET"] = (
    os.environ.get("ENABLE_LAB_RESET") == "1"
)

initial_documents = {
    1: {
        "id": 1,
        "owner": "alice",
        "title": "Secrets",
        "content": "Fictional company secrets",
    },

    2: {
        "id" : 2,
        "owner": "bob",
        "title": "Private",
        "content": "Fictional private informations"
    }
}

documents = deepcopy(initial_documents)


users_by_token = {
    "alice-token": {"username": "alice", "role": "user"},
    "bob-token": {"username": "bob", "role": "user"},
    "admin-token": {"username": "admin", "role": "admin"}
}

@app.get("/documents/<int:document_id>")

def get_docs(document_id):
    token = request.headers.get("X-API-Key")
    user = users_by_token.get(token)
    if user is None:
        return jsonify({"error": "Invalid or missing API key"}), 401
    
    document = documents.get(document_id)
    if document is None:
        return jsonify({"error": "Document not found"}), 404
    
    if user["username"] != document["owner"] and user["role"] != "admin":
        return jsonify({
            "error": "You do not have permission to access this document"
        }), 403

    return jsonify(document)


@app.patch("/documents/<int:document_id>")

def update_document(document_id):
    token = request.headers.get("X-API-Key")
    user = users_by_token.get(token)
    if user is None:
        return jsonify({"error": "Invalid or missing API key"}), 401
    
    document = documents.get(document_id)
    if document is None:
        return jsonify({"error": "Document not found"}), 404
    
    if user["username"] != document["owner"] and user["role"] != "admin":
        return jsonify({
            "error": "You do not have permission to access this document"
        }), 403

    updates = request.get_json()
    if not isinstance(updates, dict) or not updates:
        return jsonify({"error": "Changes could not be processed"}), 400
    
    allowed_fields = {"title", "content"}
    unknown_fields = set(updates) - allowed_fields
    if unknown_fields:
        return jsonify({"error": "Only title and content can be updated"}), 400

    for field, value in updates.items():
        if not isinstance(value, str):
            return jsonify({"error": f"{field} must be a string"}), 400

    document.update(updates)
    return jsonify(document)

@app.post("/lab/reset")

def reset_documents():
    if not app.config["ENABLE_LAB_RESET"]:
        return jsonify({"error": "Not found"}), 404
    
    token = request.headers.get("X-API-Key")
    user = users_by_token.get(token)
    if user is None:
        return jsonify({"error": "Invalid or missing API key"}), 401
    
    if user["role"] != "admin":
        return jsonify({"error": "Administrator access required"}), 403
    
    documents.clear()
    documents.update(deepcopy(initial_documents))
    return jsonify({"message": "Lab data reset"}), 200