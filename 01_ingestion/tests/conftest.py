import pytest

from src.config import Config
from src.generator import FakeDataFactory, TPCHGenerator

TINY_SCALE_FACTOR = "0.001"


@pytest.fixture(scope="session")
def config() -> Config:
    mp = pytest.MonkeyPatch()
    mp.setenv("SCALE_FACTOR", TINY_SCALE_FACTOR)
    mp.setenv("GCP_PROJECT_ID", "test-project")
    mp.setenv("TARGET", "test")
    mp.setenv("DUCKDB_THREADS", "2")
    mp.setenv("BATCH_SIZE", "100")
    yield Config()
    mp.undo()


@pytest.fixture(scope="session")
def generator(config: Config):
    FakeDataFactory.faker.seed_instance(1234)
    with TPCHGenerator(config) as gen:
        yield gen
