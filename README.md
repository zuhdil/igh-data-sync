# Dataverse Schema Validator & Sync

A comprehensive toolkit for Microsoft Dataverse that validates schemas and syncs data to SQLite using authoritative $metadata XML for type-accurate table creation.

## Features

### Schema Validator
- ✅ Fetches complete OData $metadata XML from Dataverse (~7 MB, 800+ entities)
- ✅ Parses entity schemas with columns, primary keys, and foreign keys
- ✅ Supports both SQLite and PostgreSQL databases
- ✅ Detects missing tables, columns, and type mismatches
- ✅ Generates JSON and Markdown validation reports
- ✅ Returns exit code 0 (passed) or 1 (failed) for CI/CD integration

### Sync Tool
- ✅ Integrated schema validation before each sync
- ✅ Authoritative schema from $metadata (not inferred)
- ✅ Option set configuration for proper INTEGER columns
- ✅ **SCD2 (Slowly Changing Dimension Type 2)** for complete historical tracking
  - Entity versioning with `valid_from`/`valid_to` temporal columns
  - Junction table versioning with relationship snapshots
  - Point-in-time queries and full audit trail
  - Optimized indexes for efficient temporal queries
- ✅ Auto-refresh authentication
- ✅ Retry with exponential backoff
- ✅ 429 rate limit handling
- ✅ Pagination via @odata.nextLink
- ✅ Concurrency control (50 parallel requests)
- ✅ Incremental sync using modifiedon timestamps
- ✅ Full JSON storage for schema evolution
- ✅ Sync state tracking and resumability

## SCD2 Historical Tracking

The sync system implements **SCD2 (Slowly Changing Dimension Type 2)** to preserve complete history of all record changes. When a record is updated in Dataverse, a new version is created instead of overwriting the old one.

### Key Features

**Entity Versioning:**
- Each record update creates a new row with updated data
- Old versions are closed by setting `valid_to` timestamp
- Current version has `valid_to = NULL`
- Query active records: `WHERE valid_to IS NULL`
- Query full history: `ORDER BY valid_from`
- Point-in-time queries: `WHERE valid_from <= ? AND (valid_to IS NULL OR valid_to > ?)`

**Junction Table Versioning:**
- Multi-select option set relationships tracked over time
- Full relationship snapshots tied to parent entity versions
- Only snapshot when parent entity changes (storage optimization)
- Query active relationships: `WHERE entity_id = ? AND valid_to IS NULL`
- Query relationship history: join on `a.valid_from = j.valid_from`

**Implementation Details:**
- Surrogate primary keys (`row_id`, `junction_id`)
- Three optimized indexes per table for efficient queries
- Change detection via `json_response` comparison
- sync_time fallback for entities without `modifiedon`
- Option set lookup tables excluded (reference data only)

**Example:**
```sql
-- Current version only
SELECT * FROM accounts WHERE valid_to IS NULL;

-- Full version history
SELECT row_id, name, valid_from, valid_to
FROM accounts
WHERE accountid = '...'
ORDER BY valid_from;

-- As of specific date
SELECT * FROM accounts
WHERE accountid = '...'
  AND valid_from <= '2024-06-01T00:00:00Z'
  AND (valid_to IS NULL OR valid_to > '2024-06-01T00:00:00Z');
```

See [Implementation Summary](specs/scd2/IMPLEMENTATION_SUMMARY.md) for detailed technical documentation.

## Architecture

### Schema Validator Workflow

The validator follows a clean 6-step workflow:

1. **Load Configuration** - Read credentials and entity list
2. **Authenticate** - OAuth authentication with automatic tenant discovery
3. **Fetch Dataverse Schemas** - Parse $metadata XML for authoritative schemas
4. **Query Database Schemas** - Extract schemas from SQLite/PostgreSQL
5. **Compare Schemas** - Detect differences (errors, warnings, info)
6. **Generate Reports** - Create JSON, Markdown reports and console summary

### Sync Workflow

The sync tool follows an 8-step workflow with integrated validation:

1. **Load Configuration** - Read credentials and entity list (with api_name mapping)
2. **Authenticate** - OAuth with auto-refresh (50-min window before expiry)
3. **Validate Schema** - Compare $metadata against database, exit on breaking changes
4. **Initialize Database** - Create missing tables and sync tracking tables
5. **Build Relationship Graph** - Extract foreign key relationships from $metadata
6. **Sync Entities** - Sync in two phases:
   - **Unfiltered entities**: Full incremental sync with pagination
   - **Filtered entities**: Transitive closure sync (only referenced records)
7. **Verify References** - (Optional with --verify) Check for dangling foreign keys
8. **Summary** - Report total records added/updated across all entities

### Filtered Entity Sync

Filtered entities use **transitive closure** to sync only records referenced by already-synced entities, minimizing data transfer.

**Algorithm:**
1. Sync all unfiltered entities first
2. For each filtered entity:
   - Extract referenced IDs from foreign keys in already-synced tables
   - Build `$filter` query: `accountid eq 'a1' or accountid eq 'a2' or ...`
   - Fetch only those records from Dataverse
3. Repeat until convergence (no new IDs found)

**Example:**

Given this configuration:
```json
{
  "entities": [
    {
      "name": "vin_candidate",
      "api_name": "vin_candidates",
      "filtered": false
    },
    {
      "name": "account",
      "api_name": "accounts",
      "filtered": true
    }
  ]
}
```

**Sync behavior:**
1. Sync **all** vin_candidates (2,000 records)
2. Extract account IDs from `vin_candidates._parentaccountid_value` (finds 150 unique IDs)
3. Sync **only those 150 accounts** instead of all 50,000 accounts in Dataverse

**Benefits:**
- 📉 Minimal data transfer (sync 150 accounts instead of 50,000)
- 🔗 Maintains referential integrity (no dangling FKs)
- ♻️ Supports transitive dependencies (account → systemuser → team)

## Project Structure

```
 igh-data-sync/
├── config/
│   ├── entities.json            # Entity configuration with filtered sync
│   └── optionsets.json          # Option set field configuration
├── .env                         # Credentials (not committed)
├── .env.example                 # Template
├── pyproject.toml               # Project metadata and dependencies
├── uv.lock                      # Locked dependencies for reproducible builds
├── .pre-commit-config.yaml      # Pre-commit hooks configuration (NEW)
├── igh_data_sync/                         # Reusable utilities
│   ├── auth.py                  # OAuth authentication with auto-refresh
│   ├── dataverse_client.py      # Async HTTP client with retry/pagination
│   ├── config.py                # Configuration loading with entity mapping
│   ├── type_mapping.py          # Data structures and type mappings
│   ├── cli/                     # Console script entry points (NEW)
│   │   ├── sync.py              # Entry point for igh-data-sync command
│   │   ├── validate.py          # Entry point for igh-data-validate command
│   │   └── generate_optionset.py # Entry point for igh-data-generate-optionset command
│   ├── validation/              # Validation components
│   │   ├── metadata_parser.py   # Parse $metadata XML
│   │   ├── dataverse_schema.py  # Fetch schemas from Dataverse
│   │   ├── database_schema.py   # Query database schemas
│   │   ├── schema_comparer.py   # Compare and detect differences
│   │   ├── report_generator.py  # Generate JSON/Markdown reports
│   │   └── validator.py         # Pre-sync validation workflow (NEW)
│   └── sync/                    # Sync components
│       ├── schema_initializer.py # Create tables from $metadata schemas
│       ├── database.py          # SQLite operations (UPSERT, tracking)
│       ├── sync_state.py        # Sync state management
│       ├── entity_sync.py       # Individual entity sync logic (NEW)
│       ├── filtered_sync.py     # Filtered entity transitive closure (NEW)
│       ├── optionset_detector.py # Detect option set fields (NEW)
│       ├── reference_verifier.py # FK integrity verification (NEW)
│       └── relationship_graph.py # FK relationship graph (NEW)
└── tests/                       # Test suite (112 tests, 65%+ coverage)
    ├── conftest.py              # Shared test fixtures
    ├── unit/                    # Unit tests (mirror igh_data_sync/ structure)
    │   ├── test_auth.py         # OAuth authentication tests
    │   ├── test_config.py       # Configuration tests
    │   ├── test_dataverse_client.py # API client tests
    │   ├── test_type_mapping.py # Type mapping tests
    │   ├── test_type_mapping_optionset.py # Option set type override tests
    │   ├── sync/
    │   │   ├── test_database.py # Database operations tests
    │   │   ├── test_database_optionset_detection.py # Option set detection tests
    │   │   ├── test_optionset_detector.py # Option set detector tests
    │   │   └── test_reference_verifier_scd2.py # SCD2 reference verification tests
    │   └── validation/
    │       ├── test_metadata_parser.py # XML parsing tests
    │       ├── test_metadata_parser_optionsets.py # Option set config tests
    │       ├── test_schema_comparer.py # Schema comparison tests
    │       └── test_validator.py # Pre-sync validation tests
    ├── e2e/                     # End-to-end integration tests
    │   ├── test_integration_sync.py # True E2E sync tests
    │   └── test_optionset_config_workflow.py # Option set config workflow tests
    └── helpers/                 # Test utilities
        ├── __init__.py
        └── fake_dataverse_client.py # Mock API client for E2E tests
```

## Installation

### As a Library (Install from PyPI or Git)

**From PyPI (when published):**
```bash
# Install with UV
uv pip install igh-data-sync

# Or with pip
pip install igh-data-sync
```

**From Git repository:**
```bash
# Install with UV
uv pip install git+https://github.com/akvo/igh-data-sync.git

# Or with pip
pip install git+https://github.com/akvo/igh-data-sync.git
```

After installation, the following CLI commands will be available:
- `igh-data-sync` - Sync Dataverse data to SQLite
- `igh-data-validate` - Validate database schema against Dataverse
- `igh-data-generate-optionset` - Generate option set configuration

## Using as a Library

You can use this package programmatically in your Python projects:

### Installation in Your Project

**Using UV:**
```bash
# Add to your project
uv add igh-data-sync

# Or from Git
uv add git+https://github.com/akvo/igh-data-sync.git
```

**Using pip:**
```bash
pip install igh-data-sync
# Or: pip install git+https://github.com/akvo/igh-data-sync.git
```

**Or add to pyproject.toml:**
```toml
[project.dependencies]
igh-data-sync = { git = "https://github.com/akvo/igh-data-sync.git" }
```

### Example Usage

**Basic sync workflow:**
```python
import asyncio
from igh_data_sync.auth import DataverseAuth
from igh_data_sync.config import load_config, load_entity_configs
from igh_data_sync.dataverse_client import DataverseClient
from igh_data_sync.sync.database import DatabaseManager
from igh_data_sync.cli.sync import run_sync_workflow

async def sync_dataverse():
    # Load configuration
    config = load_config()  # Reads from .env
    entities = load_entity_configs()  # Reads from config/entities.json

    # Authenticate
    auth = DataverseAuth(config)
    token = auth.get_token()

    # Run sync
    async with DataverseClient(config, token) as client:
        db_manager = DatabaseManager(config.sqlite_db_path)
        await run_sync_workflow(
            client=client,
            config=config,
            entities=entities,
            db_manager=db_manager,
            verify_references=True  # Optional: verify FK integrity
        )

# Run the sync
asyncio.run(sync_dataverse())
```

**Using individual components:**
```python
from igh_data_sync.validation.metadata_parser import MetadataParser
from igh_data_sync.type_mapping import map_edm_to_db_type

# Parse Dataverse metadata
parser = MetadataParser(target_db="sqlite")
schemas = parser.parse_metadata_xml(xml_content)

# Work with schemas
for entity_name, schema in schemas.items():
    print(f"Entity: {entity_name}")
    print(f"  Primary Key: {schema.primary_key}")
    print(f"  Columns: {len(schema.columns)}")
    for col in schema.columns:
        print(f"    - {col.name}: {col.data_type}")
```

**Custom entity filtering:**
```python
from igh_data_sync.config import EntityConfig
from igh_data_sync.sync.filtered_sync import FilteredSyncManager

# Create custom entity configurations
entities = [
    EntityConfig(
        name="account",
        api_name="accounts",
        filtered=True,
        description="Custom filtered sync"
    ),
    EntityConfig(
        name="contact",
        api_name="contacts",
        filtered=False,
        description="Full sync"
    )
]

# Use in your sync workflow
# ... (same as basic example above)
```

**Schema validation:**
```python
from igh_data_sync.validation.dataverse_schema import DataverseSchemaFetcher
from igh_data_sync.validation.database_schema import DatabaseSchemaQuery
from igh_data_sync.validation.schema_comparer import SchemaComparer

async def validate_schema():
    # Fetch Dataverse schemas
    fetcher = DataverseSchemaFetcher(client, target_db="sqlite")
    dv_schemas = await fetcher.fetch_schemas_from_metadata(entity_names)

    # Query database schemas
    db_query = DatabaseSchemaQuery(config, db_type="sqlite")
    db_schemas = db_query.query_all_schemas(entity_names)

    # Compare
    comparer = SchemaComparer(target_db="sqlite")
    differences = comparer.compare_all(dv_schemas, db_schemas)

    # Check for errors
    errors = [d for d in differences if d.severity == "ERROR"]
    if errors:
        print(f"Found {len(errors)} schema errors!")

    return differences
```

**Note:** The library requires:
- Configuration files: `.env` (credentials) and `config/entities.json` (entity config)
- Environment variables: `DATAVERSE_API_URL`, `DATAVERSE_CLIENT_ID`, `DATAVERSE_CLIENT_SECRET`, `DATAVERSE_SCOPE`, `SQLITE_DB_PATH`

See [Configuration](#configuration) section for details.

### For Development

**Using UV (recommended):**

```bash
# Install UV if not already installed
# See: https://docs.astral.sh/uv/getting-started/installation/
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create virtual environment and install dependencies
uv venv
source .venv/bin/activate

# Install runtime dependencies only
uv sync

# Install with dev dependencies (for development)
uv sync --all-extras

# Copy environment template
cp .env.example .env

# Edit .env with your credentials
vim .env
```

**Using pip (alternative):**

```bash
# Install in editable mode with all optional dependencies
pip install -e .[dev]

# Or runtime dependencies only
pip install -e .
```

## Development Setup

### Install Development Dependencies

```bash
# Using UV (recommended)
uv sync --all-extras

# Using pip (alternative)
pip install -e .[dev]
```

**Development tools included:**
- `pytest` - Test framework with async support
- `pytest-cov` - Code coverage reporting
- `pytest-mock` - Mocking utilities
- `ruff` - Fast Python linter and formatter
- `pylint` - Additional linting
- `pre-commit` - Git hooks for code quality
- `aioresponses` - Mock async HTTP requests

### Pre-commit Hooks

Install pre-commit hooks to automatically check code quality before commits:

```bash
# Install hooks
pre-commit install

# Run manually on all files
pre-commit run --all-files
```

**Hooks configured:**
- Trailing whitespace removal
- YAML validation
- Large file detection
- Ruff linting and formatting
- Pylint code analysis

### Running Tests

```bash
# Run all tests
pytest

# Run unit tests only
pytest tests/unit/

# Run E2E tests only
pytest tests/e2e/

# Run with coverage report
pytest --cov=lib --cov-report=term-missing

# Run specific test file
pytest tests/unit/test_auth.py -v

# Run all validation tests
pytest tests/unit/validation/ -v

# Run tests matching pattern
pytest -k "test_filtered_sync"
```

**Test Statistics:**
- 112 tests total (10 new SCD2 tests added)
- Code coverage: 65%+
- All tests passing

### Linting and Formatting

```bash
# Check code style (ruff)
ruff check igh_data_sync/ tests/

# Auto-fix issues
ruff check --fix igh_data_sync/ tests/

# Format code
ruff format igh_data_sync/ tests/

# Run pylint
pylint igh_data_sync/ tests/
```

### Type Checking

```bash
# Run type checker (if mypy is added)
mypy igh_data_sync/
```

## Configuration

### .env file
```bash
# Dataverse API Configuration
DATAVERSE_API_URL=https://your-org.api.crm.dynamics.com/api/data/v9.2/
DATAVERSE_CLIENT_ID=your-client-id-here
DATAVERSE_CLIENT_SECRET=your-client-secret-here
DATAVERSE_SCOPE=https://your-org.api.crm.dynamics.com/.default

# Database Configuration
SQLITE_DB_PATH=../dataverse_complete.db
# Or for PostgreSQL:
# POSTGRES_CONNECTION_STRING=postgresql://user:password@localhost:5432/dbname
```

### config/entities.json

Lists entities to sync/validate with singular/plural name mapping:
```json
{
  "entities": [
    {
      "name": "vin_candidate",
      "api_name": "vin_candidates",
      "filtered": false,
      "description": "All candidate records"
    },
    {
      "name": "account",
      "api_name": "accounts",
      "filtered": true,
      "description": "Filtered accounts linked via junction tables"
    }
  ]
}
```

**Field descriptions:**
- `name`: Singular entity name used in $metadata XML lookups
- `api_name`: Plural name used for API endpoints and table names
- `filtered`: If true, sync only records linked to already-synced entities
- `description`: Human-readable description

### config/optionsets.json

Defines which fields are option sets (enums) for proper INTEGER column types:

```json
{
  "vin_disease": [
    "new_globalhealtharea",
    "statuscode",
    "statecode",
    "vin_type"
  ]
}
```

**Why this matters:** Dataverse option sets (like `statuscode`) store integer codes but appear as text in metadata. This config ensures these fields are created as `INTEGER` columns instead of `TEXT`, enabling proper foreign key relationships to option set lookup tables (`_optionset_statuscode`, etc.).

**Setup (one-time after first sync):**

```bash
# 1. Run initial sync (creates TEXT columns and detects option sets)
igh-data-sync

# 2. Generate config from detected option sets
mkdir -p config
igh-data-generate-optionset > config/optionsets.json

# 3. Review generated config
cat config/optionsets.json

# 4. Delete database and re-sync with INTEGER columns
rm dataverse_complete.db
igh-data-sync
```

**After setup:** The config is loaded automatically on every sync. Regenerate when adding new entities or if Dataverse schema changes.

### Synced vs Excluded Entities

The sync configuration includes **26 entities** organized into two categories:

**Business entities (22 unfiltered):**
- VIN domain entities: vin_candidate, vin_product, vin_disease, vin_clinicaltrial, vin_capparameter, vin_routeofadministration, etc.
- Junction tables: candidate-account, candidate-systemuser, clinicaltrial-account, etc.

**Filtered entities (4 filtered):**
- Core CRM: account, contact, systemuser
- Metadata: transactioncurrency

**Excluded entities (not synced):**

The following Dataverse entities are **intentionally excluded** from sync:

**System/Infrastructure tables (18):**
- `businessunit`, `organization`, `team`, `businessunitnewsarticle`
- `importfile`, `importlog`, `importmap`, `transformationmapping`
- `pluginassembly`, `plugintype`, `sdkmessage`, `sdkmessageprocessingstep`
- `workflow`, `asyncoperation`, `bulkdeleteoperation`, `bulkdeleteoutput`
- `duplicaterule`, `duplicateruledetection`

**Identity/User Management (10):**
- `systemuserroles`, `systemuserprofiles`, `userentityinstancedata`
- `principal`, `principalobjectaccess`, `principalentitymap`
- `role`, `roleprivileges`, `privilege`, `fieldpermission`

**Address/Metadata (3):**
- `customeraddress` (generic address entity)
- `knowledgearticle`, `knowledgearticleviews`

**Portal/Web (1):**
- `adx_*` tables (Power Pages/Portal entities)

**Rationale for exclusion:**
- **System tables**: Infrastructure entities not relevant to business data
- **Identity management**: User roles/permissions managed by Dataverse
- **Portal entities**: Not applicable to this integration
- **Generic addresses**: Using specific address1/2/3 entities instead

These entities were identified by analyzing foreign key references in the synced entities against the full Dataverse $metadata. They can be added to `config/entities.json` if needed in the future.

## Usage

### Schema Validation

Validate database schema against Dataverse $metadata:

```bash
# Schema validation
igh-data-validate

# Specify database type
igh-data-validate --db-type sqlite
igh-data-validate --db-type postgresql

# Custom report paths
igh-data-validate \
  --json-report reports/schema.json \
  --md-report reports/schema.md
```

### Data Sync

Sync Dataverse entities to SQLite with integrated schema validation:

```bash
# Data synchronization
igh-data-sync

# Sync with reference verification
igh-data-sync --verify
```

The sync tool automatically:
1. Validates schema before syncing (exits on breaking changes)
2. Creates missing tables from $metadata schemas
3. Performs incremental sync using `modifiedon` timestamps
4. Handles rate limiting (429) and retries failed requests
5. Tracks sync state in `_sync_state` and `_sync_log` tables
6. Stores full JSON responses for schema evolution

**Output example:**
```
============================================================
DATAVERSE TO SQLITE SYNC
============================================================

[1/7] Loading configuration...
  ✓ Loaded config for 23 entities
  ✓ Database: ../dataverse_complete.db

[2/7] Authenticating...
  ✓ Authenticated (tenant: abc123...)

[3/7] Validating schema...
  Fetching schemas from Dataverse $metadata...

  Schema Validation Results:
    Errors: 0, Warnings: 0, Info: 2

    ℹ️  INFO [new_entity]: New entity - table will be created

  ✓ Validation passed with 0 warning(s), 2 info

[4/7] Initializing database...
  ✓ Sync tables initialized
  ✓ Created table: new_entity

[5/7] Preparing for sync...
  ✓ Schemas loaded for 23 entities

[6/7] Syncing data...
  Syncing vin_candidates...
  ✓ vin_candidates: 150 added, 23 updated
  ...

[7/7] Sync complete!
============================================================
Total records added: 1523
Total records updated: 347
============================================================
```

### Reference Verification

Verify foreign key integrity after sync to ensure the synced subset is self-contained:

```bash
# Normal sync
igh-data-sync

# Sync with reference verification
igh-data-sync --verify
```

**What it does:**
- Runs **after sync completes** as a post-sync validation step
- Uses LEFT JOIN queries to detect dangling foreign keys
- Checks: records that reference other records that don't exist
- **Exits with code 1** if integrity issues found

**When to use:**
- **Filtered entity sync** - Ensures transitive closure captured all dependencies
- **Production validation** - Verify synced subset is internally consistent
- **CI/CD pipelines** - Catch incomplete sync logic

**Example output:**
```
[7/7] Verifying references...

============================================================
Reference Verification Report
============================================================

✗ vin_candidates._parentaccountid_value → accounts: 2 dangling (100 checked)
  Missing IDs: ['acc-123', 'acc-456']

Summary: 1 table(s) with issues, 2 dangling references total
============================================================

❌ SYNC FAILED: Reference integrity issues found
```

**Note:** Verification runs on the **synced SQLite database**, not Dataverse. It validates that your local subset is internally consistent.

## Output

### Console Summary
```
============================================================
SCHEMA VALIDATION SUMMARY
============================================================
Entities checked: 23
Total issues: 5
  - Errors:   2
  - Warnings: 3
  - Info:     0
============================================================
✅ VALIDATION PASSED - No critical errors
============================================================
```

### Reports Generated

1. **schema_validation_report.json** - Machine-readable JSON with all differences
2. **schema_validation_report.md** - Human-readable Markdown report

## Testing

### Run All Tests

```bash
# Activate virtualenv
source .venv/bin/activate

# Run full test suite
pytest

# Run with verbose output
pytest -v

# Run with coverage
pytest --cov=lib --cov-report=term-missing tests/
```

### Test Coverage

Current coverage: **65%+** (112 tests passing)

**Coverage by module:**
- igh_data_sync/auth.py: 96.77%
- igh_data_sync/dataverse_client.py: 50.00%
- igh_data_sync/sync/database.py: 92%+ (includes SCD2 and junction table temporal tracking)
- igh_data_sync/sync/entity_sync.py: 57.50%
- igh_data_sync/sync/filtered_sync.py: 63.24%
- igh_data_sync/validation/validator.py: 84.51%
- igh_data_sync/type_mapping.py: 84.62%

**Test types:**
- **Unit tests** (tests/unit/): Individual component testing
  - tests/unit/test_auth.py, test_config.py, test_dataverse_client.py
  - tests/unit/test_type_mapping.py, test_type_mapping_optionset.py
  - tests/unit/sync/test_database.py (includes SCD2 entity and junction table tests)
  - tests/unit/sync/test_database_optionset_detection.py, test_optionset_detector.py
  - tests/unit/validation/test_metadata_parser.py, test_metadata_parser_optionsets.py, test_schema_comparer.py, test_validator.py
- **E2E tests** (tests/e2e/): Full workflow testing with mocked APIs
  - Complete sync workflow with SCD2 versioning
  - Incremental sync with temporal tracking
  - Filtered sync with transitive closure
  - Empty entity handling
  - Option set configuration workflow
  - Multi-select option sets with junction table versioning

### Run Specific Tests

```bash
# Run single test file
pytest tests/unit/test_auth.py -v

# Run specific test
pytest tests/e2e/test_integration_sync.py::TestE2ESync::test_filtered_sync_transitive_closure -v

# Run tests matching pattern
pytest -k "filtered" -v
```

## Schema Change Handling

The sync tool validates schemas before each sync and handles changes automatically:

| Schema Change | Severity | Behavior |
|--------------|----------|----------|
| **Type mismatch** (e.g., INT → TEXT) | ERROR | Alert and exit sync (prevents data corruption) |
| **Primary key change** | ERROR | Alert and exit sync (breaking change) |
| **Missing table** (new entity in config) | INFO | Alert and auto-create table from $metadata |
| **New column** in Dataverse | INFO | Alert and continue (stored in `json_response`) |
| **Removed column** from Dataverse | INFO | Alert and continue (column remains in DB) |
| **Entity in config but not in $metadata** | WARNING | Alert and skip entity |

**Design rationale:**
- **Exit on type/PK changes**: Ensures PostgreSQL compatibility (no flexible typing)
- **Auto-create tables**: New entities are expected when config is updated
- **No ALTER TABLE**: New columns stored in `json_response` for schema evolution
- **Keep removed columns**: Preserves historical data, no destructive changes
- **No interactivity**: All decisions automated for CI/CD compatibility

## Design Decisions

### Why $metadata XML?

**Authoritative** - Official OData CSDL schema, not inferred from data
**Complete** - ALL columns, even if null in sample data
**Type-accurate** - Exact Edm types (Int32 vs Decimal, String vs Memo)
**Non-circular** - Schema source independent of validation target
**Includes relationships** - Foreign keys via NavigationProperty elements

### Alternative Approaches (NOT used)

- ❌ **EntityDefinitions API** - Doesn't work for all entities (returns 400 errors)
- ❌ **Sample data inference** - Circular logic, misses null columns

## Development

### Adding New Validation Rules

1. Update `schema_comparer.py` with new comparison logic
2. Add corresponding tests in `tests/test_schema_comparer.py`
3. Update report generation if needed

### Supporting Additional Databases

1. Add type mappings in `type_mapping.py`
2. Implement schema query in `database_schema.py`
3. Add tests for new database type

## CI/CD Integration

The validator returns appropriate exit codes:
- **0** - Validation passed (no critical errors)
- **1** - Validation failed (critical errors detected)

Example CI workflow:
```yaml
- name: Validate Schema
  run: |
    python3 validate_schema.py --db-type sqlite
```

## Success Criteria

### Schema Validator
- ✅ Fetches $metadata XML (~7 MB, 800+ entities)
- ✅ Extracts all requested entity schemas
- ✅ Detects missing tables in database
- ✅ Detects column differences (missing, extra, type mismatches)
- ✅ Detects primary key differences
- ✅ Detects foreign key differences
- ✅ Generates JSON and Markdown reports
- ✅ Exit code 0 = passed, 1 = failed

### Sync Tool
- ✅ Integrated schema validation before each sync
- ✅ Auto-creates tables from authoritative $metadata schemas
- ✅ Exits on breaking schema changes (type/PK mismatches)
- ✅ **SCD2 temporal tracking** with entity and junction table versioning
- ✅ Incremental sync using modifiedon timestamps
- ✅ Filtered entity sync with transitive closure
- ✅ Reference verification (--verify flag)
- ✅ Pagination with @odata.nextLink
- ✅ Retry with exponential backoff (1-16s)
- ✅ Rate limiting (429) with Retry-After handling
- ✅ Concurrency control (50 parallel requests)
- ✅ Full JSON storage for schema evolution
- ✅ Sync state tracking (_sync_state, _sync_log)
- ✅ SCD2 UPSERT operations with change detection
- ✅ Option set configuration for INTEGER columns
- ✅ 112 tests (65%+ coverage), all passing
- ✅ Pre-commit hooks (ruff, pylint)
- ✅ Type checking and linting

## License

[Add your license here]
