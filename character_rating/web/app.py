"""Flask application factory for the Character Rating System."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from flask import Flask

from character_rating.config import SystemConfig
from character_rating.service import RatingService
from character_rating.web.routes.api import api_bp
from character_rating.web.routes.views import views_bp


def create_app(
    db_path: Optional[str | Path] = None,
    config: Optional[SystemConfig] = None,
    test_config: Optional[dict] = None,
) -> Flask:
    """Create and configure the Flask web application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    if test_config:
        app.config.update(test_config)

    # Default database path if unspecified
    if db_path is None:
        db_path = Path("data") / "characters.db"

    # Initialize master RatingService
    service = RatingService(db_path=db_path, config=config)
    app.config["RATING_SERVICE"] = service

    # Register blueprints
    app.register_blueprint(views_bp)
    app.register_blueprint(api_bp)

    return app
