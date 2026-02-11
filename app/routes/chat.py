"""Chat route — AI Business Advisor chat interface."""

import uuid
from flask import Blueprint, render_template, request, jsonify, session
from app.services import chat_service

chat_bp = Blueprint("chat", __name__)


@chat_bp.route("/chat")
def chat_page():
    """Render the chat interface."""
    if "chat_session_id" not in session:
        session["chat_session_id"] = str(uuid.uuid4())
    return render_template("chat.html")


@chat_bp.route("/api/chat/message", methods=["POST"])
def send_message():
    """Handle a chat message and return AI response."""
    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()

    if not user_message:
        return jsonify({"error": "Message is required."}), 400

    if "chat_session_id" not in session:
        session["chat_session_id"] = str(uuid.uuid4())
    session_id = session["chat_session_id"]

    if data.get("reset"):
        chat_service.clear_session(session_id)

    history = chat_service.get_session(session_id)

    try:
        result = chat_service.send_message(user_message, history)
    except Exception as e:
        return jsonify({"error": f"AI service error: {e}"}), 500

    chat_service.save_session(session_id, result["conversation_history"])

    return jsonify(
        {
            "response": result["response"],
            "tokens_used": result.get("tokens_used", 0),
        }
    )


@chat_bp.route("/api/chat/reset", methods=["POST"])
def reset_conversation():
    """Clear conversation history."""
    if "chat_session_id" in session:
        chat_service.clear_session(session["chat_session_id"])
    return jsonify({"status": "ok"})
