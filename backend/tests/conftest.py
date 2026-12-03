import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

# Isolate test data from the developer's data/ folder (must happen before importing app.config).
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="bpmn-impact-test-"))
os.environ.setdefault("EMBEDDING_BACKEND", "tfidf")

SAMPLES = BACKEND / "samples"


@pytest.fixture(scope="session")
def sample_repo() -> Path:
    return SAMPLES / "repos" / "ecommerce-management-system"


@pytest.fixture(scope="session")
def bpmn_v1() -> bytes:
    return (SAMPLES / "bpmn" / "order_process_v1.bpmn").read_bytes()


@pytest.fixture(scope="session")
def bpmn_v2() -> bytes:
    return (SAMPLES / "bpmn" / "order_process_v2.bpmn").read_bytes()


@pytest.fixture(scope="session")
def sample_index(sample_repo):
    from app.indexing.indexer import build_index

    return build_index("sample", "E-Commerce Management System", sample_repo.resolve(),
                       embedding_backend="tfidf")
