"""Configuration loading for Dataverse schema validator."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

try:
    # Python 3.9+
    from importlib.resources import files
except ImportError:
    # Fallback for older Python versions
    from importlib_resources import files  # type: ignore[import-not-found,no-redef]


def _get_default_config_path(filename: str) -> Path:
    """
    Get path to bundled config file in installed package.

    Args:
        filename: Name of config file (e.g., 'entities.json')

    Returns:
        Path to bundled config file

    Raises:
        FileNotFoundError: If bundled config file not found
    """
    try:
        package_config = files("igh_data_sync") / "config" / filename
        # Verify it exists by attempting to read it
        if hasattr(package_config, "read_text"):
            package_config.read_text()
            return Path(str(package_config))
    except (FileNotFoundError, AttributeError, ModuleNotFoundError) as e:
        msg = f"Bundled config file not found: igh_data_sync/config/{filename}"
        raise FileNotFoundError(msg) from e

    msg = f"Bundled config file not found: igh_data_sync/config/{filename}"
    raise FileNotFoundError(msg)


@dataclass
class Config:
    """Configuration for Dataverse API and database access."""

    api_url: str
    client_id: str
    client_secret: str
    scope: str
    sqlite_db_path: str = None
    postgres_connection_string: str = None

    def get_db_type(self) -> str:
        """Determine which database type is configured."""
        if self.postgres_connection_string:
            return "postgresql"
        elif self.sqlite_db_path:
            return "sqlite"
        else:
            msg = "No database configured. Set either SQLITE_DB_PATH or POSTGRES_CONNECTION_STRING"
            raise ValueError(
                msg,
            )


@dataclass
class EntityConfig:
    """Configuration for a single entity."""

    name: str  # Singular name from $metadata (e.g., vin_candidate)
    api_name: str  # Plural name for API endpoint (e.g., vin_candidates)
    filtered: bool
    description: str


def load_config(env_path: str | None = None) -> Config:
    """
    Load configuration from .env file or system environment variables.

    Args:
        env_path: Path to .env file (default: '.env' in current directory).
                 If the file doesn't exist, falls back to system environment variables.
                 Pass None to skip .env file loading and use only system env vars.

    Returns:
        Config object with loaded settings

    Raises:
        ValueError: If required configuration is missing
    """
    # Default to .env in current directory if not specified
    if env_path is None:
        env_path = ".env"

    # Load .env file if it exists, otherwise use system environment variables
    if Path(env_path).exists():
        load_dotenv(env_path)
    # If .env doesn't exist, load_dotenv() does nothing and we use system env vars

    # Required fields
    api_url = os.getenv("DATAVERSE_API_URL")
    client_id = os.getenv("DATAVERSE_CLIENT_ID")
    client_secret = os.getenv("DATAVERSE_CLIENT_SECRET")
    scope = os.getenv("DATAVERSE_SCOPE")

    # Validate required fields
    if not all([api_url, client_id, client_secret, scope]):
        missing = []
        if not api_url:
            missing.append("DATAVERSE_API_URL")
        if not client_id:
            missing.append("DATAVERSE_CLIENT_ID")
        if not client_secret:
            missing.append("DATAVERSE_CLIENT_SECRET")
        if not scope:
            missing.append("DATAVERSE_SCOPE")
        msg = f"Missing required environment variables: {', '.join(missing)}"
        raise ValueError(msg)

    # Optional database configuration
    sqlite_db_path = os.getenv("SQLITE_DB_PATH")
    postgres_connection_string = os.getenv("POSTGRES_CONNECTION_STRING")

    return Config(
        api_url=api_url.rstrip("/"),
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        sqlite_db_path=sqlite_db_path,
        postgres_connection_string=postgres_connection_string,
    )


def load_entities(path: str | None = None) -> list[str]:
    """
    Load entity names from entities.json.

    Args:
        path: Path to entities configuration file.
             If None, uses bundled igh_data_sync/config/entities.json

    Returns:
        List of entity names (logical names, singular form)

    Raises:
        FileNotFoundError: If config file doesn't exist
        ValueError: If config file is invalid
    """
    # Use bundled config if path not specified
    if path is None:
        config_path = _get_default_config_path("entities.json")
    else:
        config_path = Path(path)
        if not config_path.exists():
            msg = f"Entity configuration file not found: {path}"
            raise FileNotFoundError(msg)

    with Path(config_path).open(encoding="utf-8") as f:
        config = json.load(f)

    if "entities" not in config:
        msg = "Invalid config/entities.json: missing 'entities' key"
        raise ValueError(msg)

    entities = config["entities"]
    if not isinstance(entities, list):
        msg = "Invalid config/entities.json: 'entities' must be a list"
        raise TypeError(msg)

    entity_names = []
    for entity in entities:
        if not isinstance(entity, dict) or "name" not in entity:
            msg = f"Invalid entity entry: {entity}"
            raise ValueError(msg)
        entity_names.append(entity["name"])

    return entity_names


def load_entity_configs(path: str | None = None) -> list[EntityConfig]:
    """
    Load full entity configurations from entities.json.

    Auto-pluralizes entity names for API endpoints if api_name not specified.
    Pluralization: simply adds 's' to the end (e.g., vin_candidate → vin_candidates)

    Args:
        path: Path to entities configuration file.
             If None, uses bundled igh_data_sync/config/entities.json

    Returns:
        List of EntityConfig objects with both name (singular) and api_name (plural)

    Raises:
        FileNotFoundError: If config file doesn't exist
        ValueError: If config file is invalid
    """
    # Use bundled config if path not specified
    if path is None:
        config_path = _get_default_config_path("entities.json")
    else:
        config_path = Path(path)
        if not config_path.exists():
            msg = f"Entity configuration file not found: {path}"
            raise FileNotFoundError(msg)

    with Path(config_path).open(encoding="utf-8") as f:
        config = json.load(f)

    if "entities" not in config:
        msg = "Invalid config/entities.json: missing 'entities' key"
        raise ValueError(msg)

    entities = config["entities"]
    if not isinstance(entities, list):
        msg = "Invalid config/entities.json: 'entities' must be a list"
        raise TypeError(msg)

    entity_configs = []
    for entity in entities:
        if not isinstance(entity, dict):
            msg = f"Invalid entity entry: {entity}"
            raise TypeError(msg)

        name = entity.get("name", "")

        # Auto-pluralize if api_name not specified
        # Simple rule: add 's' to the end
        api_name = entity.get("api_name", name + "s" if name else "")

        entity_configs.append(
            EntityConfig(
                name=name,
                api_name=api_name,
                filtered=entity.get("filtered", False),
                description=entity.get("description", ""),
            ),
        )

    return entity_configs
