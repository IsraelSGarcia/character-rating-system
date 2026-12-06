"""HTML view routes for the Character Rating web dashboard."""

from __future__ import annotations

from flask import Blueprint, Response, render_template

views_bp = Blueprint("views", __name__)

FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <polygon points="50,5 64,36 98,36 70,57 81,91 50,70 19,91 30,57 2,36 36,36" fill="#6366f1"/>
</svg>"""


@views_bp.route("/")
def index():
    """Render the primary Single-Page Dashboard."""
    return render_template("index.html")


@views_bp.route("/favicon.ico")
def favicon():
    """Serve SVG favicon with 200 OK."""
    return Response(FAVICON_SVG, mimetype="image/svg+xml")

