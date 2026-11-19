"""Area pubblica: home e placeholder del player (M4)."""

from flask import Blueprint, render_template

play_bp = Blueprint("play", __name__)


@play_bp.route("/")
def home():
    return render_template("play/home.html")


@play_bp.route("/play/")
def play_index():
    return render_template("play/coming.html")
