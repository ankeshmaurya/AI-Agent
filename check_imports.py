#!/usr/bin/env python
"""Comprehensive import and path verification script."""

import sys
import os
from pathlib import Path

print("=" * 70)
print("COMPREHENSIVE PROJECT VERIFICATION")
print("=" * 70)

# Change to project directory
project_root = Path(__file__).parent
os.chdir(project_root)

# 1. Check Python version
print("\n1. PYTHON ENVIRONMENT:")
print("-" * 70)
print(f"Python version: {sys.version}")
print(f"Python executable: {sys.executable}")
print(f"Project root: {project_root}")

# 2. Check all required libraries
print("\n2. CHECKING INSTALLED LIBRARIES:")
print("-" * 70)

libraries = [
    'flask',
    'flask_socketio',
    'langgraph',
    'pydantic',
    'httpx',
    'pytest'
]

all_libs_ok = True
for lib in libraries:
    try:
        __import__(lib)
        print(f"✓ {lib:20} - OK")
    except ImportError as e:
        print(f"✗ {lib:20} - MISSING: {e}")
        all_libs_ok = False

# 3. Check all app imports
print("\n3. CHECKING APPLICATION IMPORTS:")
print("-" * 70)

imports_to_check = [
    ("app", "Main app package"),
    ("app.api", "API module"),
    ("app.api.server", "Server module"),
    ("app.agents", "Agents module"),
    ("app.agents.planner", "Planner module"),
    ("app.graph", "Graph module"),
    ("app.graph.state", "State module"),
    ("app.graph.nodes", "Nodes module"),
    ("app.graph.factory", "Factory module"),
    ("app.graph.workflow", "Workflow module"),
    ("app.llm", "LLM module"),
    ("app.llm.openai_client", "OpenAI client"),
    ("app.llm.interfaces", "LLM interfaces"),
    ("app.llm.schemas", "LLM schemas"),
    ("app.memory", "Memory module"),
    ("app.memory.store", "Memory store"),
    ("app.memory.integration", "Memory integration"),
    ("app.tools", "Tools module"),
    ("app.tools.http_adapters", "HTTP adapters"),
    ("app.tools.interfaces", "Tool interfaces"),
]

failed_imports = []
for import_name, description in imports_to_check:
    try:
        __import__(import_name)
        print(f"✓ {import_name:30} - {description}")
    except Exception as e:
        print(f"✗ {import_name:30} - {description}")
        print(f"  └─ Error: {str(e)[:70]}")
        failed_imports.append((import_name, str(e)))

# 4. Check file paths referenced in code
print("\n4. CHECKING FILE PATHS:")
print("-" * 70)

paths_to_check = [
    ("main.py", "Main entry point"),
    ("requirements.txt", "Dependencies"),
    ("app/api/server.py", "Flask server"),
    ("app/graph/state.py", "Graph state"),
    ("app/graph/nodes.py", "Graph nodes"),
    ("app/graph/factory.py", "Graph factory"),
    ("app/graph/workflow.py", "Graph workflow"),
    ("app/llm/openai_client.py", "OpenAI client"),
    ("app/llm/interfaces.py", "LLM interfaces"),
    ("app/llm/schemas.py", "LLM schemas"),
    ("app/agents/planner.py", "Planner"),
    ("app/memory/store.py", "Memory store"),
    ("app/memory/integration.py", "Memory integration"),
    ("app/tools/http_adapters.py", "HTTP adapters"),
    ("app/tools/interfaces.py", "Tool interfaces"),
    ("app/dashboard/templates/premium_dashboard.html", "Dashboard"),
    ("data", "Data directory"),
]

all_paths_ok = True
for file_path, description in paths_to_check:
    full_path = project_root / file_path
    if full_path.exists():
        print(f"✓ {file_path:45} - {description}")
    else:
        print(f"✗ {file_path:45} - {description} (NOT FOUND)")
        all_paths_ok = False

# 5. Check for data directory
print("\n5. CHECKING DATA DIRECTORIES:")
print("-" * 70)

data_dirs = ["data", "data/uploads", "logs"]
for data_dir in data_dirs:
    dir_path = project_root / data_dir
    if dir_path.exists():
        print(f"✓ {data_dir:30} - exists")
    else:
        print(f"○ {data_dir:30} - will be created on first run")

# 6. Summary
print("\n6. VERIFICATION SUMMARY:")
print("=" * 70)

if not failed_imports and all_paths_ok and all_libs_ok:
    print("✓✓✓ ALL CHECKS PASSED - PROJECT IS READY TO RUN ✓✓✓")
    sys.exit(0)
else:
    print("⚠ SOME CHECKS FAILED - SEE ABOVE FOR DETAILS ⚠")
    if not all_libs_ok:
        print("\n  ACTION: Run 'pip install -r requirements.txt'")
    if not all_paths_ok:
        print("\n  ACTION: Check file paths above")
    if failed_imports:
        print(f"\n  ACTION: Fix {len(failed_imports)} import error(s)")
    sys.exit(1)
